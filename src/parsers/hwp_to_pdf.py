"""HWP -> PDF, always one page per sheet (PrintMethod=0). Checks page counts."""
import sys, os, glob, time, csv
import win32com.client as win32
import pymupdf as fitz

sys.stdout.reconfigure(encoding="utf-8")
base = os.path.abspath(sys.argv[1])
outdir = os.path.join(base, "PDF")
files = [p for p in sorted(glob.glob(os.path.join(glob.escape(base), "원본", "*.hwp"))) if len(sys.argv) < 3 or sys.argv[2] in __import__("unicodedata").normalize("NFC", p)]

def pages_of(path):
    try:
        return fitz.open(stream=open(path, "rb").read(), filetype="pdf").page_count
    except Exception:
        return None

hwp = win32.gencache.EnsureDispatch("HWPFrame.HwpObject")
rows = []
for n, f in enumerate(files, 1):
    name = os.path.splitext(os.path.basename(f))[0]
    out = os.path.join(outdir, name + ".pdf")
    tmp = os.path.join(outdir, f"_tmp{n}.pdf")
    expected = got = None
    try:
        if not hwp.Open(f, "HWP", "forceopen:true"):
            raise RuntimeError("open failed")
        expected = hwp.PageCount
        pset = hwp.HParameterSet.HPrint
        hwp.HAction.GetDefault("Print", pset.HSet)
        pset.PrintMethod = 0
        pset.filename = tmp
        pset.PrinterName = "Hancom PDF"
        pset.Device = hwp.PrintDevice("PDF")
        hwp.HAction.Execute("Print", pset.HSet)
        last = -1
        for _ in range(400):  # wait until the file is complete
            time.sleep(1)
            size = os.path.getsize(tmp) if os.path.exists(tmp) else -1
            if size > 0 and size == last and pages_of(tmp):
                break
            last = size
        got = pages_of(tmp)
        os.replace(tmp, out)
    except Exception as e:
        print(n, "FAIL", name, e, flush=True)
    finally:
        hwp.Clear(1)
    rows.append((name, expected, got))
    print(n, len(files), expected, got, name[:40], flush=True)
hwp.Quit()
with open("pages2.csv", "w", newline="", encoding="utf-8-sig") as g:
    csv.writer(g).writerows(rows)
print("done. page mismatch:", [r for r in rows if r[1] != r[2] or r[2] is None])
