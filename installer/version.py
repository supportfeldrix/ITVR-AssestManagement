import pathlib
print((pathlib.Path(__file__).resolve().parent.parent / "VERSION").read_text().strip())
