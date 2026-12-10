"""Read STL files directly or as members of ZIP archives."""
import io
import zipfile

import trimesh


def load_members(path, member=None, legacy_encoding=None):
    if path.suffix.lower() != ".zip":
        if member is not None or legacy_encoding is not None:
            raise ValueError("Archive options require a ZIP source.")
        yield path.name, trimesh.load_mesh(path, file_type="stl")
        return
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            name = entry.filename
            if legacy_encoding and not entry.flag_bits & 0x800:
                name = name.encode("cp437").decode(legacy_encoding)
            if name.lower().endswith(".stl") and (member is None or name == member):
                yield name, trimesh.load_mesh(io.BytesIO(archive.read(entry)), file_type="stl")
