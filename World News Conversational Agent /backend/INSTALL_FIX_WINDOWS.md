# Windows install fix

This ZIP intentionally does not include `backend/uv.lock` because the old lockfile contained an internal package registry URL.

Run from `backend`:

```powershell
Remove-Item Env:UV_DEFAULT_INDEX -ErrorAction SilentlyContinue
Remove-Item Env:UV_INDEX_URL -ErrorAction SilentlyContinue
Remove-Item Env:PIP_INDEX_URL -ErrorAction SilentlyContinue
Remove-Item Env:PIP_EXTRA_INDEX_URL -ErrorAction SilentlyContinue

uv lock --refresh --default-index https://pypi.org/simple
uv sync --default-index https://pypi.org/simple
```
