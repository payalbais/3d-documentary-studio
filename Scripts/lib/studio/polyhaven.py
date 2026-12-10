"""Download free CC0 assets from Poly Haven (no API key, no cost). Files are cached; re-runs reuse them."""
import json, os, urllib.request

_UA = {"User-Agent": "3D-Studio-render/1.0"}
_API = "https://api.polyhaven.com"


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=120) as r:
        return r.read()


def _download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(_get(url))
    os.replace(tmp, path)
    return path


def texture(asset, cache_dir, res="2k", maps=("Diffuse", "Rough", "Displacement")):
    """Return {map_name: local_path}, e.g. texture('large_sandstone_blocks_01', cache_dir)."""
    cache_dir = os.path.abspath(cache_dir)  # Blender resolves relative paths against the .blend, not the cwd
    files = json.loads(_get(f"{_API}/files/{asset}"))
    out = {}
    for m in maps:
        entry = files[m][res]
        fmt = "jpg" if "jpg" in entry else next(iter(entry))
        url = entry[fmt]["url"]
        out[m] = _download(url, os.path.join(cache_dir, asset, os.path.basename(url)))
    return out


def hdri(asset, cache_dir, res="2k"):
    cache_dir = os.path.abspath(cache_dir)
    files = json.loads(_get(f"{_API}/files/{asset}"))
    url = files["hdri"][res]["hdr"]["url"]
    return _download(url, os.path.join(cache_dir, "hdri", os.path.basename(url)))


def real_size_m(asset, default=2.0):
    """Real-world tile size in metres (Poly Haven 'dimensions' are in mm)."""
    try:
        dims = json.loads(_get(f"{_API}/info/{asset}")).get("dimensions")
        return dims[0] / 1000.0 if dims else default
    except Exception:
        return default
