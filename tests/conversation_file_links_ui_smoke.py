"""Reply file links and chat cards open files the same way: preview, image viewer or folder; remote paths never touch the disk."""
import os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen');os.environ.setdefault('QT_QUICK_BACKEND','software')
os.environ.setdefault('UMEKO_LANGUAGE','zh')
from PySide6.QtCore import QCoreApplication,QEvent,QMetaObject,QObject,Qt,Q_ARG
from PySide6.QtGui import QColor,QImage
from PySide6.QtTest import QTest
from app.sheet_preview import SHEET,OFFICE_REL,PACKAGE_REL
from main import create_application

with tempfile.TemporaryDirectory(prefix='umeko-reply-links-ui-') as temporary:
    base=Path(temporary);os.environ['UMEKO_DATA_DIR']=str(base/'profile');os.environ['UMEKO_WEBVIEW_COMPONENT_DIR']=str(base/'missing-components')
    workspace=base/'示例 项目';workspace.mkdir()
    (workspace/'说明.md').write_text('# 季度说明\n\n本季度完成三项交付。\n',encoding='utf-8')
    (workspace/'方案.docx').write_bytes(b'PK\x03\x04 synthetic document; never opened')
    (workspace/'tool.exe').write_bytes(b'MZ synthetic program; never run')
    image=QImage(64,40,QImage.Format_RGB32);image.fill(QColor('#e8efff'));assert image.save(str(workspace/'图片.png'))
    sheet=workspace/'数据 表.xlsx'
    with ZipFile(sheet,'w') as z:
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{SHEET}" xmlns:r="{OFFICE_REL}"><sheets><sheet name="汇总" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',f'<Relationships xmlns="{PACKAGE_REL}"><Relationship Id="r1" Type="{OFFICE_REL}/worksheet" Target="worksheets/sheet.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet.xml',f'<worksheet xmlns="{SHEET}"><sheetData><row><c r="A1" t="inlineStr"><is><t>地区</t></is></c><c r="B1"><v>12</v></c></row></sheetData></worksheet>')
    with patch('app.webview.configure'):
        app,engine,controller=create_application()
    window=engine.rootObjects()[0];warnings=[];engine.warnings.connect(lambda es:warnings.extend(str(e) for e in es))
    controller.store.data['workspace']=str(workspace);controller._view.workspace=str(workspace)
    controller.store.data['desktop']['autoOpenSubmissions']=False
    def find(name):
        pending=[window.contentItem()]
        while pending:
            item=pending.pop()
            if item.objectName()==name:return item
            if item.objectName()!='webSurfaceLoader':pending.extend(item.childItems())
        raise AssertionError(name)
    def wait(check):
        for _ in range(400):
            QTest.qWait(25)
            if check():return
        raise AssertionError('Timeout: '+str(warnings))
    def open_link(target):
        window.setProperty('notification','')
        QMetaObject.invokeMethod(window,'openConversationFile',Q_ARG('QVariant',{'kind':'file','target':target,'line':0}),Q_ARG('QVariant',controller))
        QTest.qWait(80)
    def previewing(path,kind):
        state=controller.documentPreview.state
        return pane.property('mode')=='document' and state.get('path')==str(path) and state.get('kind')==kind and not state.get('busy')
    pane=find('webPane');viewer=window.findChild(QObject,'imagePreview')
    # Workspace-relative and absolute paths open in the right pane.
    open_link('说明.md');wait(lambda:previewing(workspace/'说明.md','markdown'))
    open_link(str(sheet));wait(lambda:previewing(sheet,'xlsx'))
    assert controller.documentPreview.state.get('sheetRows')==[['地区','12']]
    # Images open in the image viewer.
    open_link('图片.png');wait(lambda:viewer.property('visible'))
    QMetaObject.invokeMethod(viewer,'close');QTest.qWait(150)
    # Other files are shown in their folder and never handed to their program.
    with patch('app.plugin_file_actions.subprocess.Popen') as launched,patch('app.controller.QDesktopServices.openUrl',return_value=True) as opened:
        for name in ('方案.docx','tool.exe'):
            open_link(name)
        if sys.platform=='win32':
            assert [call.args[0][-1] for call in launched.call_args_list]==[str(workspace/'方案.docx'),str(workspace/'tool.exe')],launched.call_args_list
        files={str(workspace/'方案.docx'),str(workspace/'tool.exe')}
        assert not [c for c in opened.call_args_list if c.args[0].toLocalFile().replace('/',os.sep) in files],opened.call_args_list
    # A missing file shows the existing notice.
    open_link('已删除.md');assert window.property('notification')=='文件已移动或不存在'
    # UNC and device paths are refused before any filesystem call.
    touched=[]
    def guard(real):
        # Other timers in the app keep using the disk; only remote paths are recorded and never passed on.
        def check(self,*args,**kwargs):
            if str(self).startswith(('\\\\','//')):
                touched.append(str(self));return False
            return real(self,*args,**kwargs)
        return check
    before=dict(controller.documentPreview.state)
    with patch.object(Path,'exists',guard(Path.exists)),patch.object(Path,'is_dir',guard(Path.is_dir)),\
            patch('app.controller.QDesktopServices.openUrl',side_effect=lambda url:touched.append(url.toString())):
        for target in ('\\\\host\\share\\a.md','//host/share/a.md','\\\\?\\C:\\x\\a.md','\\\\.\\C:\\x\\a.md'):
            open_link(target)
            assert window.property('notification')=='',target
    assert touched==[],touched
    assert controller.documentPreview.state.get('path')==before.get('path')
    # A chat card for a workbook previews in coding mode too, like the reply link.
    QMetaObject.invokeMethod(find('closeWebPaneButton'),'clicked');wait(lambda:not pane.property('opened'))
    controller._handle_pi_event(controller._view,{'type':'tool','id':'reply-links','name':'submit_to_chatbox','state':'done','args':{'items':[{'path':str(sheet)}]},'media':[{'path':str(sheet),'title':sheet.name,'kind':'file'}]})
    QTest.qWait(300)
    card=find('openChatbox_reply-links_0')
    QTest.mouseClick(window,Qt.LeftButton,Qt.NoModifier,card.mapToScene(card.boundingRect().center()).toPoint())
    wait(lambda:previewing(sheet,'xlsx'))
    output=ROOT/'artifacts/screenshots';output.mkdir(parents=True,exist_ok=True);assert window.grabWindow().save(str(output/'reply-file-links-card-xlsx.png'))
    assert not [w for w in warnings if 'Main.qml' in w or 'ChatboxMedia' in w or 'SelectableText' in w],warnings
    controller.close();engine.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
    print('REPLY_FILE_LINKS_UI_OK: relative and absolute previews, workbook in coding mode, image viewer, folder for other files, missing notice, remote paths refused, card and link alike')
