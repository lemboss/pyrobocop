"""Проверки статических показателей классов."""

import ast
import unittest

from pyrobocop import class_design

try:
    from hamcrest import assert_that, equal_to
except ImportError:
    from tests.matchers import assert_that, equal_to


class TestClassDesign(unittest.TestCase):
    """Проверяет связи методов и локальное наследование."""

    def test_lcom4_counts_disconnected_method_groups(self):
        tree = ast.parse(
            "class Parcel:\n"
            " def load(self): return self.size\n"
            " def save(self): return self.size\n"
            " def send(self): return self.route\n"
        )
        assert_that(class_design.cohesion(tree.body[0])["lcom4"], equal_to(2))

    def test_lcc_counts_transitive_links_between_public_methods(self):
        tree = ast.parse(
            "class Parcel:\n"
            " def load(self): return self.left\n"
            " def save(self): return self.left + self.right\n"
            " def send(self): return self.right\n"
        )
        assert_that(class_design.cohesion(tree.body[0])["lcc"], equal_to(1.0))

    def test_tcc_counts_only_direct_public_pairs(self):
        tree = ast.parse(
            "class Parcel:\n"
            " def load(self): return self.left\n"
            " def save(self): return self.left + self.right\n"
            " def send(self): return self.right\n"
        )
        assert_that(class_design.cohesion(tree.body[0])["tcc"], equal_to(0.67))

    def test_private_method_and_constructor_are_excluded_from_tcc(self):
        tree = ast.parse(
            "class Parcel:\n"
            " def __init__(self): self.size = 1\n"
            " def read(self): return self.size\n"
            " def write(self): return self.size\n"
            " def _flush(self): return 1\n"
        )
        assert_that(class_design.cohesion(tree.body[0])["tcc"], equal_to(1.0))

    def test_hidden_factors_count_names_by_python_convention(self):
        tree = ast.parse(
            "class Parcel:\n"
            " label = 1\n"
            " _secret = 2\n"
            " def show(self): return self.label\n"
            " def _hide(self): return self._secret\n"
        )
        assert_that(
            class_design.hiding(tree.body[0]),
            equal_to({"mhf": 0.5, "ahf": 0.5}),
        )

    def test_inheritance_counts_local_depth_and_children(self):
        tree = ast.parse(
            "class Root: pass\n"
            "class Middle(Root): pass\n"
            "class Leaf(Middle): pass\n"
        )
        assert_that(
            class_design.inheritance({"sample.py": tree})[("sample.py", 2)],
            equal_to({"dit": 1, "noc": 1, "partial": False}),
        )

    def test_unknown_base_marks_depth_as_partial(self):
        tree = ast.parse("class Parcel(External): pass\n")
        assert_that(
            class_design.inheritance({"sample.py": tree})[("sample.py", 1)],
            equal_to({"dit": 1, "noc": 0, "partial": True}),
        )

    def test_imported_base_counts_as_project_child(self):
        trees = {
            "base.py": ast.parse("class Root: pass\n"),
            "child.py": ast.parse(
                "from base import Root\nclass Parcel(Root): pass\n"
            ),
        }
        assert_that(
            class_design.inheritance(trees)[("base.py", 1)]["noc"],
            equal_to(1),
        )

    def test_unknown_method_call_marks_cohesion_as_partial(self):
        tree = ast.parse(
            "class Parcel:\n"
            " def read(self): return self.dynamic()\n"
            " def write(self): return self.size\n"
        )
        assert_that(
            class_design.cohesion(tree.body[0])["partial"], equal_to(True)
        )
