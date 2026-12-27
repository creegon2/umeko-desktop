"""Run the real window in a fresh Qt process, even alongside QCoreApplication tests."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class LazyPopupTests(unittest.TestCase):
    def test_first_use_and_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software',
                       QT_FORCE_STDERR_LOGGING='1', USERPROFILE=directory, HOME=directory,
                       UMEKO_PET_TEST_MUTE='1', UMEKO_DISABLE_COMMAND_HOST='1',
                       UMEKO_DATA_DIR=str(base / 'data'), PI_CODING_AGENT_DIR=str(base / 'agent'),
                       QML_DISK_CACHE_PATH=str(base / 'qml'))
            result = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), '--exercise', str(base)], cwd=ROOT,
                env=env, capture_output=True, text=True, timeout=90, creationflags=HIDDEN)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn('.qml:', result.stderr)
            self.assertNotIn('items in the process of being created at engine destruction', result.stderr)


def exercise(base):
    sys.path.insert(0, str(ROOT))
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest
    from main import create_application

    app, engine, backend = create_application()
    assert app.platformName() == 'offscreen'
    window = engine.rootObjects()[0]
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))

    def find(name):
        return window.findChild(QObject, name)

    def wait(check, label):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            QTest.qWait(20)
            if check():
                return
        raise AssertionError((label, warnings))

    def escape(popup):
        QTest.keyClick(window, Qt.Key_Escape)
        wait(lambda: not popup.property('visible'), popup.objectName())

    try:
        window.finishProviderWelcome(False)
        surface = find('documentSurfaceLoader')
        assert not surface.property('active') and not surface.property('item')
        # A view change cancels a download without creating its viewer.
        window.setProperty('remoteOpenRequest', 'previous-session')
        backend.newSession()
        wait(lambda: window.property('firstFrameNotified'), 'first frame')
        assert not window.property('remoteOpenRequest')
        assert not window.property('mediaOverlayActive')
        assert all(find(name) is None for name in ('workspacePicker', 'imagePreview', 'videoPreview'))

        QTest.keyClick(window, Qt.Key_N, Qt.ControlModifier)
        picker = find('workspacePicker')
        assert picker and picker.property('visible') and picker.property('newConversation')
        wait(lambda: find('localPathInput').hasActiveFocus(), 'initial picker focus')
        escape(picker)
        assert backend.saveDesktopSettings('{"remoteWorkspaceEnabled":true}')
        window.openWorkspacePicker('remote')
        assert picker.property('activeTab') == 'remote' and not picker.property('newConversation')
        assert backend.saveDesktopSettings('{"remoteWorkspaceEnabled":false}')
        wait(lambda: picker.property('activeTab') == 'local', 'remote preference binding')
        folder = base / 'Project #1'
        folder.mkdir()
        picker.chooseLocalUrl(folder.as_uri())
        wait(lambda: not picker.property('visible'), 'folder chosen')
        assert Path(backend._view.workspace) == folder

        images = []
        for i in range(2):
            path = base / f'{i}.png'
            image = QImage(48 + i, 32, QImage.Format_RGB32)
            image.fill(0xff335577 + i)
            assert image.save(str(path))
            images.append(backend.chatboxFileInfo(str(path)))
        # A card hover can start loading but must never show or block chat.
        window.prepareMediaPreview('image')
        assert not window.property('mediaOverlayActive')
        window.setProperty('remoteOpenRequest', 'old')
        window.previewChatImage(images[1], images)
        viewer = find('imagePreview')
        assert viewer.property('currentIndex') == 1 and window.property('mediaOverlayActive')
        backend.remoteFiles.opened.emit('old', images[0])
        wait(lambda: find('imagePreviewPicture').property('implicitWidth') == 49, 'second image')
        viewer.step(1)
        wait(lambda: find('imagePreviewPicture').property('implicitWidth') == 48, 'wraparound')
        escape(viewer)
        assert not window.property('mediaOverlayActive')
        window.setProperty('remoteOpenRequest', 'next')
        backend.remoteFiles.opened.emit('next', images[0])
        assert viewer.property('visible') and viewer.property('currentIndex') == 0
        viewer.close()
        wait(lambda: not viewer.property('visible'), 'close remote preview')

        document = base / 'note.txt'
        document.write_text('read this', encoding='utf-8')
        window.previewChatDocument({'kind': 'text', 'path': str(document)}, '', None)
        wait(lambda: surface.property('active') and find('documentPreviewText')
             and find('documentPreviewText').property('text') == 'read this', 'document text')
        find('closeWebPaneButton').clicked.emit()
        wait(lambda: not surface.property('item') and not backend.documentPreview.state, 'document release')

        video = {'kind': 'video', 'title': 'Silent clip'}
        encoder = shutil.which('ffmpeg')
        if encoder:
            clip = base / 'clip.mp4'
            subprocess.run([encoder, '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                            'color=blue:s=160x90:r=10:d=10', '-an', '-c:v', 'mpeg4', str(clip)],
                           check=True, timeout=15, creationflags=HIDDEN)
            video.update(path=str(clip), videoUrl=clip.as_uri())
        window.prepareMediaPreview('video')
        wait(lambda: find('videoPreview') is not None, 'video hover')
        assert not window.property('mediaOverlayActive') and not find('studyVideoPlayer')
        # Include the idle settings preload even on fast machines.
        window.setProperty('settingsPreload', True)
        wait(lambda: find('settingsPage') is not None, 'settings preload')
        window.openConversationSearch()
        wait(lambda: window.property('searchVisible'), 'search opened')
        QTest.keyClick(window, Qt.Key_Escape)
        wait(lambda: not window.property('searchVisible'), 'hidden popups must not intercept Escape')
        window.previewVideo(video)
        player = find('videoPreview')
        wait(lambda: player.property('opened'), 'video opening')
        deck = find('studyVideoPlayer')
        assert deck.width() == window.width() and window.property('mediaOverlayActive')
        if encoder:
            wait(lambda: deck.property('playing'), 'silent playback')
            deck.pause()
            wait(lambda: not deck.property('playing'), 'pause')
        find('studyVideoMute').clicked.emit()
        assert find('studyVideoMute').property('glyph') == 'audio-muted'
        escape(player)
        wait(lambda: not find('studyVideoPlayer'), 'decoder released')
        window.previewVideo(video)
        assert player.property('visible')
        window.hide()
        wait(lambda: not window.property('mediaOverlayActive'), 'hidden window')
        assert not warnings, warnings
    finally:
        backend.close()
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--exercise']:
        exercise(Path(sys.argv[2]))
    else:
        unittest.main()
