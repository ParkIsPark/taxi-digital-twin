"""Restore Codyssey Unity assets from the original Kakaomobility ZIP."""

import argparse
from pathlib import Path, PurePosixPath
import tarfile
from tempfile import NamedTemporaryFile
import zipfile


PACKAGES = (
    "animation/carwheel_move",
    "animation/kickboard_fall",
    "effect/MapSetting_2",
    "map/street_main",
    "object/car_taxi",
    "object/obs_car_1",
    "object/obs_car_2",
    "object/obs_kickboard",
)
ASSET_FOLDERS = {"00_Model", "Map", "object", "effect", "animation"}
PROJECT = Path(__file__).resolve().parent.parent / "module1_simulation"


def read_unitypackage(source):
    """Yield each GUID's path, metadata, and optional file contents together."""
    with tarfile.open(fileobj=source, mode="r|gz") as package:
        current = None
        files = {}
        for member in package:
            guid, _, name = member.name.strip("/").partition("/")
            if guid != current:
                if files:
                    yield files
                current, files = guid, {}
            if member.isfile() and name in {"pathname", "asset", "asset.meta"}:
                with package.extractfile(member) as entry:
                    files[name] = entry.read()
        if files:
            yield files


def write_asset(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            temp.replace(path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


def guid_from(meta):
    for line in meta.splitlines():
        if line.startswith(b"guid: "):
            return line
    raise ValueError("Missing Unity GUID in asset metadata.")


def restore_asset(assets, files, check):
    if "pathname" not in files or "asset.meta" not in files:
        raise ValueError("Incomplete asset entry in Unity package.")

    name = files["pathname"].decode("utf-8-sig").strip("\0\r\n")
    if name == "Assets":
        return None

    parts = PurePosixPath(name).parts
    if (len(parts) < 2 or parts[0] != "Assets" or parts[1] not in ASSET_FOLDERS
            or any(part == ".." or ":" in part or "\\" in part for part in parts)):
        raise ValueError(f"Unexpected course asset path: {name}")

    target = assets.joinpath(*parts[1:])
    meta = target.with_name(target.name + ".meta")
    if not target.resolve().is_relative_to(assets) or not meta.resolve().is_relative_to(assets):
        raise ValueError(f"Course asset path leaves the project: {name}")

    contents = files.get("asset")
    present = target.is_dir() if contents is None else target.is_file()
    expected_guid = guid_from(files["asset.meta"])
    if meta.is_file():
        if guid_from(meta.read_bytes()) != expected_guid:
            raise ValueError(f"Conflicting Unity GUID for {name}")
    elif check or (present and contents is not None):
        raise ValueError(f"Missing course metadata for {name}")

    if present and meta.is_file():
        return target
    if check:
        raise ValueError(f"Missing course asset: {name}")
    if target.exists() and not present:
        raise ValueError(f"Conflicting file type for {name}")

    target.parent.mkdir(parents=True, exist_ok=True)
    if not meta.is_file():
        write_asset(meta, files["asset.meta"])
    if contents is None:
        target.mkdir(exist_ok=True)
    else:
        write_asset(target, contents)
    return target


def restore_archive(archive_path, project, check):
    assets = (project / "Assets").resolve(strict=True)
    paths = set()
    with zipfile.ZipFile(archive_path) as archive:
        for name in PACKAGES:
            package_name = f"Kakaomobility/Modeling/{name}.unitypackage"
            with archive.open(package_name) as package:
                for files in read_unitypackage(package):
                    target = restore_asset(assets, files, check)
                    if target is not None:
                        paths.add(target)
                # Finish the entry so zipfile checks its CRC.
                while package.read(1024 * 1024):
                    pass
            print(f"{'Checked' if check else 'Restored'} {name}", flush=True)
    print(f"{len(paths)} course asset and folder paths.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Path to Kakaomobility.zip")
    parser.add_argument("--check", action="store_true", help="Check existing asset paths and GUIDs")
    args = parser.parse_args()
    try:
        restore_archive(args.archive, PROJECT, args.check)
    except (OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
