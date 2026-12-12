#!/usr/bin/env python3
"""Build Huawei CDN URLs and catalogue public firmware package metadata."""

import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


CDN = "update.dbankcdn.com"
FAMILIES = ("HWHOTA_hota_900_9", "HWHOTA_hotaMigrate_900_9")
PUBLICATIONS = ("pub_13", "pub_1")
ALPHABET = {char: index for index, char in enumerate(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
)}
METADATA_LIMIT = 1024 * 1024
FIELDS = (
    "model", "cust", "vendor", "version", "catalogue_id", "date", "sources",
    "package_root", "manifest_url", "manifest_status", "zip_url", "zip_bytes", "sha256",
)


def shard(identifier, width=2):
    """Low byte of Java String.hashCode for the ASCII path identifier."""
    value = 0
    for char in identifier:
        value = (31 * value + ord(char)) & 0xFF
    return f"{value:0{width}x}"


def relative_path(path):
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", path) or any(
        part in {"", ".", ".."} for part in path.split("/")
    ):
        raise ValueError(f"Invalid relative CDN path: {path!r}")
    return path


def v3_root(family, identifiers, publication, shard_width):
    for identifier in identifiers:
        if not re.fullmatch(r"(?:[0-9a-f]{32}|[A-Za-z0-9_-]{22})", identifier):
            raise ValueError("An identifier must be 32 lowercase hex digits or 22 Base64url characters")
    bucket = shard(identifiers[0], shard_width)
    path = "/".join(identifiers)
    return f"https://{CDN}/download/data/{publication}/{family}/{bucket}/v3/{path}/"


def cdn_root(url):
    parsed = urlsplit(url)
    if (parsed.scheme not in {"http", "https"} or parsed.netloc != CDN
            or parsed.query or parsed.fragment):
        raise ValueError("Expected a public Huawei CDN package root without a query or fragment")
    path = parsed.path.removesuffix("/full/filelist.xml").strip("/")
    relative_path(path)
    return f"https://{CDN}/{path}/"


class HuaweiRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = urlsplit(newurl)
        if destination.scheme != "https" or destination.netloc != CDN:
            raise ValueError("Unexpected firmware CDN redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def resolve(root):
    url = root + "full/filelist.xml"
    try:
        with build_opener(HuaweiRedirects()).open(url, timeout=12) as response:
            manifest_directory = response.url.rsplit("/", 1)[0] + "/"
            data = response.read(METADATA_LIMIT + 1)
    except HTTPError as error:
        error.close()
        return f"HTTP {error.code}", []
    except (URLError, TimeoutError, ValueError):
        return "request failed", []
    if len(data) > METADATA_LIMIT:
        return "oversized manifest", []
    try:
        manifest = ET.fromstring(data)
        vendor = manifest.find("vendorInfo")
        main_package = vendor.get("package") if vendor is not None else None
        packages = []
        for file in manifest.findall("./files/file"):
            name = file.findtext("spath", "")
            if not name.lower().endswith(".zip") or (main_package and name != main_package):
                continue
            size = file.findtext("size", "")
            digest = file.findtext("sha256", "").lower()
            packages.append({
                "zip_url": manifest_directory + relative_path(name),
                "zip_bytes": size if size.isdigit() else "",
                "sha256": digest if re.fullmatch(r"[0-9a-f]{64}", digest) else "",
            })
    except (ET.ParseError, ValueError):
        return "invalid manifest", []
    return ("HTTP 200" if packages else "HTTP 200, no firmware ZIP"), packages


def decode_archive(path):
    """Read the 18-bit LZW records used by the public Firm Finder archives."""
    encoded = path.read_text(encoding="ascii").strip()
    if len(encoded) % 3 or not encoded:
        raise ValueError(f"Invalid Firm Finder archive: {path}")
    table = [chr(index - 24) if index >= 24 else "" for index in range(256)]
    pieces = []
    previous = ""
    for offset in range(0, len(encoded), 3):
        a, b, c = map(ALPHABET.__getitem__, encoded[offset:offset + 3])
        code = a | b << 6 | c << 12
        if code < len(table):
            phrase = table[code]
        elif code == len(table) and previous:
            phrase = previous + previous[0]
        else:
            raise ValueError(f"Invalid LZW code in {path} at character {offset}")
        pieces.append(phrase)
        if previous:
            table.append(previous + phrase[0])
            if len(table) == (1 << 18) - 1:
                del table[256:]
        previous = phrase
    return json.loads("".join(pieces))


def archive_rows(path, model):
    for entry in decode_archive(path):
        # V2 compatibility rows contain build names, not package URLs.
        if len(entry) != 6 or not isinstance(entry[0], int):
            continue
        archive_id, model_cust, vendor, version, root, date = entry
        name, _, cust = model_cust.partition(" - ")
        if name != model:
            continue
        yield dict(model=name, cust=cust, vendor=vendor, version=version,
                   catalogue_id=str(archive_id), date=date, sources=path.name,
                   package_root=cdn_root(root))


def catalog(args):
    rows = {}
    for path in args.archives:
        for row in archive_rows(path, args.model):
            key = tuple(row[field] for field in ("cust", "vendor", "version", "package_root"))
            if key in rows:
                old = rows[key]
                for field in ("sources", "catalogue_id", "date"):
                    old[field] = ";".join(sorted(set(old[field].split(";") + [row[field]])))
            else:
                rows[key] = row
    if args.extra:
        with args.extra.open(newline="", encoding="utf-8") as source:
            for row in csv.DictReader(source):
                if row["model"] == args.model:
                    row["package_root"] = cdn_root(row["package_root"])
                    key = tuple(row[field] for field in ("cust", "vendor", "version", "package_root"))
                    rows[key] = row
    selected = [row for row in rows.values() if (not args.cust or row["cust"] == args.cust)
                and args.version in row["version"]]
    results = {}
    if args.check:
        roots = sorted({row["package_root"] for row in selected})
        with ThreadPoolExecutor(max_workers=args.jobs) as workers:
            results = dict(zip(roots, workers.map(resolve, roots)))
    writer = csv.DictWriter(sys.stdout, FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in sorted(selected, key=lambda item: (item["cust"], item["vendor"], item["version"], item["package_root"])):
        root = row["package_root"]
        row["manifest_url"] = root + "full/filelist.xml"
        status, packages = results.get(root, (row.get("manifest_status", "not checked"), []))
        row["manifest_status"] = status
        if args.check:
            row.update(zip_url="", zip_bytes="", sha256="")
        for package in packages or [{}]:
            writer.writerow({**row, **package})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    v3 = commands.add_parser("v3", help="construct a candidate URL from exact path identifiers")
    v3.add_argument("identifier")
    v3.add_argument("second_identifier", nargs="?")
    v3.add_argument("--family", choices=FAMILIES)
    v3.add_argument("--publication", choices=PUBLICATIONS, default="pub_13")
    v3.add_argument("--shard-width", type=int, choices=(1, 2), default=2,
                    help="minimum hexadecimal shard width, default 2")
    v3.add_argument("--file", default="full/filelist.xml")
    legacy = commands.add_parser("tds", help="construct an older URL from a known G, g and v tuple")
    legacy.add_argument("group", type=int)
    legacy.add_argument("service", type=int)
    legacy.add_argument("package_id", type=int)
    legacy.add_argument("--file", default="full/filelist.xml")
    lookup = commands.add_parser("resolve", help="read a known package manifest and list the firmware ZIPs")
    lookup.add_argument("url")
    archive = commands.add_parser("catalog", help="read public Firm Finder archive snapshots")
    archive.add_argument("archives", nargs="+", type=Path)
    archive.add_argument("--model", default="LYA-L29")
    archive.add_argument("--cust", type=str.upper, help="limit the catalogue to one CUST code")
    archive.add_argument("--version", default="", help="include only package names containing this version")
    archive.add_argument("--extra", type=Path, help="merge extra rows from a CSV with the catalogue schema")
    archive.add_argument("--check", action="store_true", help="check each distinct public manifest once")
    archive.add_argument("--jobs", type=int, default=4, choices=range(1, 9), metavar="1–8")
    args = parser.parse_args()
    try:
        if args.command == "v3":
            ids = [args.identifier] + ([args.second_identifier] if args.second_identifier else [])
            for family in (args.family,) if args.family else FAMILIES:
                print(v3_root(family, ids, args.publication, args.shard_width) + relative_path(args.file))
        elif args.command == "tds":
            if min(args.group, args.service, args.package_id) <= 0:
                raise ValueError("The G, g and v values must be positive integers")
            path = relative_path(args.file)
            print(f"https://{CDN}/TDS/data/files/p3/s15/G{args.group}/g{args.service}/v{args.package_id}/f1/{path}")
        elif args.command == "resolve":
            root = cdn_root(args.url)
            status, packages = resolve(root)
            print(json.dumps({"manifest": root + "full/filelist.xml", "status": status, "packages": packages}, indent=2))
            return 0 if packages else 1
        else:
            catalog(args)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
