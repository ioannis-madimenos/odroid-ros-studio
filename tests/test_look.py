"""The files of the page: they work in old browser engines, colours come from the two looks, no words for things that are gone."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "static")


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


CSS = {f: re.sub(r"/\*.*?\*/", "", read("static", f), flags=re.S) for f in sorted(os.listdir(STATIC)) if f.endswith(".css")}
JS = {f: read("static", f) for f in sorted(os.listdir(STATIC)) if f.endswith(".js")}


class Packages(unittest.TestCase):
    def test_every_module_is_in_the_packages(self):
        for script in (("packaging", "build_deb.sh"), ("packaging", "windows", "build.py")):
            for f in os.listdir(ROOT):
                if f.endswith(".py"):
                    self.assertRegex(read(*script), rf"\b{re.escape(f)}\b", script)

    def test_the_taskbar_of_windows_knows_the_app(self):
        app_id = re.search(r'^WINDOWS_APP_ID = "(.+?)"', read("computer.py"), re.M)[1]
        self.assertIn(f'!define APP_ID "{app_id}"', read("packaging", "windows", "installer.nsi"))


class OldEngines(unittest.TestCase):
    """Chromium 102, the engine of Ubuntu 22.04 and 24.04."""

    def test_css(self):
        for name, css in CSS.items():
            for bad in (":has(", "color-mix(", "oklch(", "@import", "@layer", "&:", "& ."):
                self.assertNotIn(bad, css, name)
            self.assertEqual(css.count("@container"), 1 if name == "world.css" else 0, name)      # that one only shows a word more
            self.assertEqual(re.findall(r"url\(\s*[\"']?https?:", css), [], name)

    def test_js(self):
        for name, js in JS.items():
            self.assertEqual(re.findall(r"\.(?:toSorted|toReversed|toSpliced)\(|Object\.groupBy|Promise\.withResolvers|Array\.fromAsync", js), [], name)

    def test_nothing_comes_from_the_internet(self):
        self.assertEqual(re.findall(r"(?:src|href)=\"(?:https?:)?//[^\"]+", read("static", "index.html")), [])


class Colours(unittest.TestCase):
    # white on a filled button, words on Start blocks and warnings, shadows, block colours, LED, a mask
    FINE = re.compile(r"#fff\b|#000 70%|#2b1d00|#efbd5a|#2f6fdb|#bb5718|#5c3a40|#ff5b5b|rgba\(255, 91, 91, \.6\)|rgba\(0, 0, 0, \.22\)|rgba\(255, 255, 255, \.35\)|%23[0-9a-f]{6}")

    def test_only_the_looks_name_colours(self):
        for name in ("app.css", "blocks.css", "setup.css", "shell.css", "home.css", "robotpage.css", "pages.css", "finder.css"):
            css = re.sub(r"[^{}]*\{[^}]*--bg:[^}]*\}", "", CSS[name])
            css = "\n".join(x for x in css.splitlines() if "/* file types */" not in x)
            self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b(?=[^{}]*\})|rgba?\([^)]*\)", self.FINE.sub("", css)), [], name)

    def test_both_looks_have_the_same_names(self):
        blocks = re.findall(r"([^{}]*)\{([^}]*--bg:[^}]*)\}", CSS["app.css"])
        self.assertEqual(len(blocks), 2)
        dark, light = ({n for n in re.findall(r"(--[\w-]+):", b)} for _, b in blocks)
        self.assertEqual(light - dark, set())
        used = set(re.findall(r"var\((--[\w-]+)\)", "".join(CSS.values()) + "".join(JS.values())))
        known = set(re.findall(r"(--[\w-]+)\s*[:\"',]", "".join(CSS.values()) + "".join(JS.values())))
        self.assertEqual(used - known, set())


class Words(unittest.TestCase):
    def test_names_of_things_that_are_gone(self):
        files = {"index.html": read("static", "index.html"), "README.md": read("README.md"), **JS, **{f: read(f) for f in ("blocks_runtime.py", "blocks_api.py", "server.py", "hardware.py", "studio.py", "examples.py")}}
        for name, text in files.items():
            for bad in ("Advanced", "under Devices", "Open Devices", "Try in Practice", "switch to Practice", "Your boards", "your board"):
                self.assertNotIn(bad, text, name)

    def test_every_id_is_there(self):
        html, js = read("static", "index.html"), "".join(JS.values())
        ids = set(re.findall(r"\bid=\\?\"([\w-]+)", html + js)) | set(re.findall(r"\.id = \"([\w-]+)", js))
        asked = set(re.findall(r"\$\(\"#([\w-]+)\"", js))
        self.assertEqual(asked - ids, set())


if __name__ == "__main__":
    unittest.main()
