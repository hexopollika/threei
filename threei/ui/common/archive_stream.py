"""Bounded archive payload writes shared by layer bundles and sessions."""

from hashlib import sha256
from io import BytesIO
from numpy.lib import format as np_format

CHUNK_SIZE = 1024 * 1024


class payload_writer_t:
    def __init__(self, outgoing, control, stage, completed, total):
        self.outgoing = outgoing
        self.control = control
        self.stage = stage
        self.completed = completed
        self.total = total
        self.digest = sha256()

    def write(self, data):
        view = memoryview(data).cast("B")
        for offset in range(0, len(view), CHUNK_SIZE):
            self.control.check()
            chunk = view[offset : offset + CHUNK_SIZE]
            self.outgoing.write(chunk)
            self.digest.update(chunk)
            self.completed += len(chunk)
            self.control.report(self.stage, self.completed, self.total)
        return len(view)


def array_size(array) -> int:
    if array.dtype.hasobject:
        raise ValueError("Object arrays cannot be saved in an archive")
    header = BytesIO()
    np_format.write_array_header_2_0(
        header, np_format.header_data_from_array_1_0(array)
    )
    return header.tell() + array.nbytes
