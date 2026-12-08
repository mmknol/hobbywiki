"""MkDocs-hook: een map met een index.md krijgt in het menu de titel van die
index (de eerste regel '# Titel'), dus 'DG-1000' in plaats van 'Dg 1000'."""
import os


def on_nav(nav, config, files):
    def loop(items):
        for item in items:
            if not item.is_section:
                continue
            eerste = item.children[0] if item.children else None
            if eerste is not None and eerste.is_page and eerste.is_index:
                pad = os.path.join(config["docs_dir"], eerste.file.src_path)
                with open(pad, encoding="utf-8") as f:
                    regel = f.readline().strip()
                if regel.startswith("# "):
                    item.title = regel[2:].strip()
            loop(item.children)
    loop(nav.items)
    return nav
