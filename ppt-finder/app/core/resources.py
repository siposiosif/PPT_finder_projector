"""Stream optional data from the one-file executable without unpacking it at launch."""
from contextlib import contextmanager
import io
import os
import sys
import zipfile


class ArchiveSlice(io.RawIOBase):
    """Expose just one uncompressed PKG entry as a seekable file for ZipFile."""

    def __init__(self, source, start, length):
        self.source = source
        self.start = start
        self.length = length
        self.seek(0)

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.source.tell() - self.start

    def seek(self, offset, whence=os.SEEK_SET):
        if whence == os.SEEK_END:
            offset += self.length
        elif whence == os.SEEK_CUR:
            offset += self.tell()
        if offset < 0:
            raise OSError("Seek before embedded archive")
        return self.source.seek(self.start + offset) - self.start

    def readinto(self, buffer):
        remaining = self.length - self.tell()
        if remaining <= 0:
            return 0
        return self.source.readinto(memoryview(buffer)[:remaining])


@contextmanager
def embedded_zip(name):
    from PyInstaller.archive.readers import CArchiveReader

    package = CArchiveReader(sys.executable)
    offset, length, _, compressed, kind = package.toc[name]
    if compressed or kind != "a":
        raise ValueError(f"Expected an uncompressed resource archive for {name}")
    with open(sys.executable, "rb") as source:
        entry = ArchiveSlice(source, package._start_offset + offset, length)
        with io.BufferedReader(entry) as stream, zipfile.ZipFile(stream) as archive:
            yield archive
