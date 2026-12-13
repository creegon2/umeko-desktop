"""Release what QML-created text helpers reference once QML deletes them.

PySide keeps the Python wrapper of an object created through qmlRegisterType
after QML deletes it (PYSIDE-1407). Everything that dead wrapper references
stays alive with it: the QQuickTextDocument and QTextDocument wrappers of its
text and every QTextFrame wrapper enumerated from that document. Over a long
conversation this grows by one document per destroyed text delegate.

Each text helper therefore drops its references twice over:
- release(), called from Component.onDestruction in QML. Unlike
  document = null it neither notifies QML nor edits the document, so no
  binding or text layout runs again for a component that is going away.
- forget_on_destroy, when Qt deletes the object, for owners that QML or
  Python delete without running Component.onDestruction.
"""
import weakref


def forget_on_destroy(owner, forget):
    """Call forget(owner) when Qt deletes owner.

    forget must only drop Python references: the Qt object is already being
    destroyed and its children may be gone.
    """
    reference = weakref.ref(owner)

    def destroyed():
        alive = reference()
        if alive is not None:
            forget(alive)

    owner.destroyed.connect(destroyed)
