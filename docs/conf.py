"""Sphinx configuration for the Tracehound documentation. Pages are Markdown, read through MyST;
the API reference is generated from the docstrings."""

import tracehound

project = "Tracehound"
author = "Shan Asif"
copyright = "2026, Shan Asif"
release = version = tracehound.__version__

extensions = ["myst_parser", "sphinx.ext.autodoc", "sphinx_copybutton"]
source_suffix = {".md": "markdown"}
exclude_patterns = ["_build"]

myst_heading_anchors = 4  # GitHub-style anchors, so "page.md#section" links work
myst_enable_extensions = ["colon_fence"]

autodoc_member_order = "bysource"
autodoc_typehints = "signature"
autodoc_default_options = {"members": True, "undoc-members": False}

html_theme = "pydata_sphinx_theme"
html_title = "Tracehound"
html_baseurl = "https://shanaweb.github.io/tracehound/"
html_show_sourcelink = False
html_theme_options = {
    "github_url": "https://github.com/shanAweb/tracehound",
    "icon_links": [
        {
            "name": "PyPI",
            "url": "https://pypi.org/project/tracehound/",
            "icon": "fa-brands fa-python",
        }
    ],
    "navbar_align": "left",
    "show_toc_level": 2,
    "navigation_with_keys": False,
}
