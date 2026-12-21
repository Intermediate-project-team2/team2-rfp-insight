import pythoncom
from win32com.storagecon import STGM_READ, STGM_SHARE_EXCLUSIVE
MODE = STGM_READ | STGM_SHARE_EXCLUSIVE

def _read(stg, name):
    s = stg.OpenStream(name, None, MODE, 0)
    size = s.Stat(1)[2]
    return s.Read(size)

class OleFileIO:
    def __init__(self, path):
        import shutil, tempfile, os
        fd, tmp = tempfile.mkstemp(suffix=".hwp", dir="."); os.close(fd)
        shutil.copyfile(path, tmp)
        self.root = pythoncom.StgOpenStorage(os.path.abspath(tmp), None, MODE)
        self.body = self.root.OpenStorage("BodyText", None, MODE, None, 0)
    def listdir(self):
        return [["BodyText", st[0]] for st in self.body.EnumElements()]
    def openstream(self, e):
        data = _read(self.root, e) if isinstance(e, str) else _read(self.body, e[1])
        class S:
            def read(_): return data
        return S()
