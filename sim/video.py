import struct


def chunk(tag, payload):
    return tag + struct.pack("<I", len(payload)) + payload + b"\x00" * (len(payload) % 2)


def header(width, height, fps, count, largest):
    main = struct.pack("<14I", round(1_000_000 / fps), largest * fps, 0, 0x10, count,
                       0, 1, largest, width, height, 0, 0, 0, 0)
    stream = struct.pack("<4s4sIHH8I4h", b"vids", b"MJPG", 0, 0, 0, 0, 1, fps,
                         0, count, largest, 0xFFFFFFFF, 0, 0, 0, width, height)
    bitmap = struct.pack("<IiiHH4sIiiII", 40, width, height, 1, 24, b"MJPG",
                         width * height * 3, 0, 0, 0, 0)
    video = chunk(b"LIST", b"strl" + chunk(b"strh", stream) + chunk(b"strf", bitmap))
    return chunk(b"LIST", b"hdrl" + chunk(b"avih", main) + video)


class Video:
    def __init__(self, output, width, height, fps):
        self.out = output
        self.width, self.height, self.fps = width, height, fps
        self.frames = []
        self.largest = 0
        blank = header(width, height, fps, 0, 0)
        output.write(b"RIFF\x00\x00\x00\x00AVI " + blank + b"LIST\x00\x00\x00\x00")
        self.movi = output.tell()
        output.write(b"movi")

    def add(self, jpeg):
        offset = self.out.tell() - self.movi
        self.frames.append(struct.pack("<4sIII", b"00dc", 0x10, offset, len(jpeg)))
        self.largest = max(self.largest, len(jpeg))
        self.out.write(chunk(b"00dc", jpeg))

    def finish(self):
        movi_size = self.out.tell() - self.movi
        self.out.write(chunk(b"idx1", b"".join(self.frames)))
        size = self.out.tell()
        self.out.seek(4)
        self.out.write(struct.pack("<I", size - 8))
        self.out.seek(12)
        self.out.write(header(self.width, self.height, self.fps, len(self.frames), self.largest))
        self.out.seek(self.movi - 4)
        self.out.write(struct.pack("<I", movi_size))
