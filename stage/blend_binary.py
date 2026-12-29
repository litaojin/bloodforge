"""Read-only Blender container access via Blender Asset Tracer (GPL-3.0-or-later).

BAT owns the SDNA/BHead decoding; no Blender executable or Python API is used.
"""
from contextlib import ExitStack, contextmanager
import gzip
import os
from pathlib import Path
from struct import error as StructError
from tempfile import TemporaryDirectory


_MAX_STAGED_BYTES = 8 * 1024**3
_MAX_ZSTD_WINDOW_BYTES = 128 * 1024**2
_CHUNK = 1024**2
_NATIVE_HEADER = b'BLENDER17-01v0502'


def _check_blocks(stream, path):
    """Guard against BAT treating EOF as ENDB or following invalid lengths."""
    from blender_asset_tracer.blendfile.header import BlendFileHeader

    header = BlendFileHeader(stream, path)
    layout, fields = header.create_block_header_struct()
    end = os.fstat(stream.fileno()).st_size
    while True:
        offset = stream.tell()
        raw = stream.read(layout.size)
        if len(raw) != layout.size:
            # Older writers use a short, eight-byte ENDB marker.
            if header.file_format_version == 0 and raw == b"ENDB\0\0\0\0":
                break
            raise ValueError(f"{path}: missing or truncated Blender ENDB block")
        block = fields(*layout.unpack(raw))
        if block.code == b"ENDB":
            break
        if not 0 <= block.len <= end - stream.tell():
            raise ValueError(f"{path}: invalid Blender block length at byte {offset}")
        stream.seek(block.len, os.SEEK_CUR)
    stream.seek(0)


@contextmanager
def open_blend(path: Path, *, legacy_only=False):
    """Yield a read-only BAT BlendFile; compressed inputs stage to bounded disk."""
    from blender_asset_tracer.blendfile import BlendFile, exceptions, magic_compression

    path = Path(path)
    compression_types = magic_compression.Compression
    with ExitStack() as stack:
        source = stack.enter_context(path.open("rb"))
        compression = magic_compression.find_compression_type(source)
        source.seek(0)
        if compression == compression_types.NONE:
            stream, raw_path = source, path
        elif compression in (compression_types.ZSTD, compression_types.GZIP):
            if compression == compression_types.ZSTD:
                import zstandard

                reader = zstandard.ZstdDecompressor(max_window_size=_MAX_ZSTD_WINDOW_BYTES).stream_reader(
                    source, read_across_frames=True, closefd=False
                )
            else:
                reader = gzip.GzipFile(fileobj=source)
            raw_path = Path(stack.enter_context(TemporaryDirectory(prefix="stage-blend-"))) / "staged.blend"
            remaining = _MAX_STAGED_BYTES
            with reader, raw_path.open("xb") as staged:
                while chunk := reader.read(min(_CHUNK, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError(f"{path}: decompressed .blend exceeds staging limit")
                    staged.write(chunk)
            stream = stack.enter_context(raw_path.open("rb"))
        else:
            raise ValueError(f"{path}: not a recognized Blender file")
        if legacy_only and compression != compression_types.GZIP:
            # Mirror the core's supported header on the same stream we'll import.
            if stream.read(len(_NATIVE_HEADER)) == _NATIVE_HEADER:
                raise ValueError('bloodforge is not built; run make')
            stream.seek(0)

        class _ReadOnlyBlend(BlendFile):
            def _open_file(self, path, mode):
                self.is_compressed = compression != compression_types.NONE
                self.raw_filepath = raw_path
                return stream

            def mark_modified(self):
                raise OSError("Stage opens Blender files read-only")

        try:
            _check_blocks(stream, path)
            blend = _ReadOnlyBlend(path, mode="rb")
        except (exceptions.BlendFileError, StructError, IndexError) as exc:
            raise ValueError(f"{path}: invalid Blender container ({exc})") from exc
        with blend:
            yield blend
