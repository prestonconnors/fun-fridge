from pathlib import Path

import pytest

from deploy.patch_nginx import BEGIN_MARKER, INSERTION_MARKER, patch_site


def test_nginx_patch_is_idempotent_and_preserves_existing_content(tmp_path):
    site = tmp_path / "site.conf"
    fragment = tmp_path / "fragment.conf"
    site.write_text(
        "server {\n    location = / { return 302 /elsewhere; }\n"
        f"{INSERTION_MARKER}\n}}\n",
        encoding="utf-8",
    )
    fragment.write_text(
        f"{BEGIN_MARKER}\n    location /fridge/ {{ proxy_pass http://127.0.0.1:10930/; }}\n",
        encoding="utf-8",
    )

    assert patch_site(site, fragment) is True
    first_result = site.read_text(encoding="utf-8")
    assert first_result.count(BEGIN_MARKER) == 1
    assert "location = / { return 302 /elsewhere; }" in first_result
    assert patch_site(site, fragment) is False
    assert site.read_text(encoding="utf-8") == first_result


def test_nginx_patch_refuses_ambiguous_target(tmp_path):
    site = tmp_path / "site.conf"
    fragment = tmp_path / "fragment.conf"
    site.write_text("server {}\n", encoding="utf-8")
    fragment.write_text(BEGIN_MARKER, encoding="utf-8")

    with pytest.raises(RuntimeError, match="unique nginx insertion marker"):
        patch_site(site, fragment)
    assert site.read_text(encoding="utf-8") == "server {}\n"
