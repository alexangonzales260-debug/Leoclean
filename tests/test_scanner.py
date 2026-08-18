import pathlib
import shutil

from leoclean.core.scanner import DiskScanner, MB

PROJECT = pathlib.Path(__file__).resolve().parents[1]
FIXTURE = PROJECT / "test_folder"


def build_fixture() -> None:
    shutil.rmtree(FIXTURE, ignore_errors=True)
    cases: dict[str, int] = {
        "big.bin": 8 * MB,
        "nested/image.png": 3 * MB,
        "nested/deep/notes.txt": 1 * MB + 1,
        "report.pdf": 2 * MB,
    }
    for rel, size in cases.items():
        target = FIXTURE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"A" * size)


def main() -> None:
    build_fixture()
    scan = DiskScanner(FIXTURE, top_n=100)
    files = scan.largest_files()

    assert files, "no files returned"
    assert len(files) == 4
    sizes = [f.size_mb for f in files]
    assert sizes == sorted(sizes, reverse=True), "not sorted by size desc"
    assert files[0].path.endswith("big.bin"), files[0]
    assert files[1].mime_type == "image/png", files[1]
    assert files[2].mime_type == "application/pdf", files[2]
    assert files[3].mime_type == "text/plain", files[3]

    print(f"OK: {len(files)} files scanned in {FIXTURE}\n")
    for f in files:
        print(f"{f.size_mb:>9.2f} MB  {f.mime_type:<25}  {f.path}")


if __name__ == "__main__":
    main()