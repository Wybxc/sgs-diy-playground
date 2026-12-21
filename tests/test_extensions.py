from __future__ import annotations

import sys
from pathlib import Path

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.extensions import (
    ContentError,
    ContentRegistry,
    ExtensionLoader,
    ExtensionLoadError,
    source_digest,
)
from sgs.rules.fixture.cards import fixture_deck
from sgs.rules.fixture.constants import GANGLIE, PAOXIAO, STRIKE_LIMIT_KEY, UNLIMITED_STRIKES
from sgs.rules.fixture.package import fixture_bundle
from sgs.rules.fixture.rules import make_rulebook, make_state
from sgs.rules.sdk.types import (
    ExtensionPackage,
    GeneralDef,
    PackageRequirement,
    SkillDef,
)
from tests.helpers import build_runtime, enter_play

EXAMPLE = Path(__file__).parent / "extension_examples" / "two_generals"


def test_builtin_fixture_is_an_immutable_pinned_bundle() -> None:
    first = fixture_bundle()
    second = fixture_bundle()
    assert first == second
    assert len(first.packages) == 1
    pin = first.packages[0]
    assert pin.name == "sgs.fixture.standard-skills"
    assert len(pin.digest) == 64
    assert pin.lock in first.version
    assert {skill.id for skill in first.skills} == {
        SkillId("standard.jianxiong"),
        SkillId("standard.hujia"),
        SkillId("standard.rende"),
        SkillId("standard.jijiang"),
        SkillId("standard.wusheng"),
        SkillId("standard.paoxiao"),
        SkillId("standard.kurou"),
        SkillId("standard.zhiheng"),
        SkillId("standard.jiuyuan"),
        SkillId("standard.yingzi"),
        SkillId("standard.fanjian"),
        SkillId("standard.qingguo"),
        SkillId("standard.luoshen"),
        SkillId("standard.jijiu"),
        SkillId("standard.qingnang"),
        SkillId("standard.biyue"),
        SkillId("standard.lijian"),
        SkillId("standard.wushuang"),
        SkillId("standard.longdan"),
        SkillId("standard.jieyin"),
        SkillId("standard.mashu"),
        SkillId("standard.tieji"),
        SkillId("standard.tuxi"),
        SkillId("standard.xiaoji"),
        SkillId("standard.qixi"),
        SkillId("standard.qianxun"),
        SkillId("standard.lianying"),
        SkillId("standard.ke_ji"),
        GANGLIE,
        SkillId("standard.fankui"),
        SkillId("standard.guicai"),
        SkillId("standard.jizhi"),
        SkillId("standard.qicai"),
        SkillId("standard.luoyi"),
        SkillId("standard.tiandu"),
        SkillId("standard.yiji"),
        SkillId("standard.guanxing"),
        SkillId("standard.kongcheng"),
        SkillId("standard.guose"),
        SkillId("standard.liuli"),
    }
    assert {general.name for general in first.generals} == {
        "曹操",
        "关羽",
        "张飞",
        "孙权",
        "夏侯惇",
        "黄盖",
        "周瑜",
        "甄姬",
        "华佗",
        "貂蝉",
        "刘备",
        "吕布",
        "马超",
        "司马懿",
        "黄月英",
        "张辽",
        "赵云",
        "孙尚香",
        "甘宁",
        "陆逊",
        "吕蒙",
        "许褚",
        "郭嘉",
        "诸葛亮",
        "大乔",
    }
    assert first.general("关羽").max_health == 4
    assert first.general("曹操").skills == ("standard.jianxiong", "standard.hujia")
    assert first.general("刘备").skills == ("standard.rende", "standard.jijiang")
    book = make_rulebook(first)
    assert book.bundle is first
    assert not hasattr(book, "register")


def test_loader_dynamically_imports_package_and_runtime_uses_only_bundle() -> None:
    loader = ExtensionLoader()
    bundle = loader.load_paths([EXAMPLE])
    assert len(loader.loaded) == 1
    loaded = loader.loaded[0]
    assert loaded.pin.name == "test.two-generals" and loaded.pin.version == "1.0.0"
    assert loaded.digest == source_digest(EXAMPLE)
    assert loaded.module_name == f"_sgs_extension_{loaded.digest[:24]}"
    assert loaded.module_name in sys.modules
    assert [pin.name for pin in bundle.packages] == ["test.two-generals"]
    assert {general.name for general in bundle.generals} == {"孙权", "张飞"}
    with pytest.raises(ContentError):
        bundle.general("关羽")

    book = make_rulebook(bundle)
    state = make_state(fixture_deck()[:8], generals=("孙权", "张飞"), rules=book)
    assert [player.name for player in state.players.values()] == ["孙权", "张飞"]
    assert state.players[PlayerId(2)].skills[0].skill == PAOXIAO
    result = book.query_modifier(STRIKE_LIMIT_KEY, 1, state, subject=PlayerId(2))
    assert result.value == UNLIMITED_STRIKES
    assert result.contributions[0].skill == PAOXIAO

    runtime, rules, _recorder = build_runtime(
        generals=("孙权", "张飞"), cards=fixture_deck()[:8], bundle=bundle
    )
    enter_play(runtime, 2)
    assert runtime.triggers is rules and rules.bundle == bundle


def test_loading_same_package_twice_is_idempotent_but_changed_source_is_a_new_version(
    tmp_path: Path,
) -> None:
    registry = ContentRegistry()
    loader = ExtensionLoader(registry)
    first = loader.load_source(EXAMPLE)
    again = loader.load_source(EXAMPLE)
    assert first.pin == again.pin and first.digest == again.digest

    changed = tmp_path / "two_generals"
    changed.mkdir()
    original = (EXAMPLE / "__init__.py").read_text()
    (changed / "__init__.py").write_text(original + "\n# changed source bytes\n")
    with pytest.raises(ExtensionLoadError, match="already installed with different content"):
        loader.load_source(changed)
    fresh_loader = ExtensionLoader()
    replacement = fresh_loader.load_source(changed)
    assert replacement.package.name == first.package.name
    assert replacement.package.version == first.package.version
    assert replacement.digest != first.digest
    assert replacement.module_name != first.module_name


def test_missing_entrypoint_import_error_and_missing_sources_are_explicit(tmp_path: Path) -> None:
    empty = tmp_path / "empty.py"
    empty.write_text("VALUE = 1\n")
    with pytest.raises(ExtensionLoadError, match="SGS_EXTENSION"):
        ExtensionLoader().load_source(empty)

    broken = tmp_path / "broken.py"
    broken.write_text("raise RuntimeError('import boom')\n")
    with pytest.raises(ExtensionLoadError, match="import boom"):
        ExtensionLoader().load_source(broken)

    with pytest.raises(ExtensionLoadError):
        ExtensionLoader().load_source(tmp_path / "does_not_exist.py")
    no_python = tmp_path / "assets"
    no_python.mkdir()
    (no_python / "readme.txt").write_text("no code")
    with pytest.raises(ExtensionLoadError, match="no Python sources"):
        source_digest(no_python)


def package(
    name: str,
    skills: tuple[SkillDef, ...] = (),
    generals: tuple[GeneralDef, ...] = (),
    *,
    requires: tuple[PackageRequirement, ...] = (),
) -> ExtensionPackage:
    return ExtensionPackage(
        name=name, version="1", skills=skills, generals=generals, requires=requires
    )


def test_exact_dependency_pins_and_cross_package_collisions_are_checked() -> None:
    digest_a = "a" * 64
    digest_b = "b" * 64
    skill = SkillDef(SkillId("test.alpha"), "alpha")
    base = package("base", skills=(skill,))
    registry = ContentRegistry()
    registry.install(base, digest=digest_a)

    good_registry = ContentRegistry()
    good_registry.install(base, digest=digest_a)
    dependent = package("dependent", requires=(PackageRequirement("base", digest_a),))
    good_registry.install(dependent, digest=digest_b)
    bundle = good_registry.resolve()
    assert [pin.name for pin in bundle.packages] == ["base", "dependent"]
    assert bundle.requirements == (PackageRequirement("base", digest_a),)

    wrong_pin_registry = ContentRegistry()
    wrong_pin_registry.install(base, digest=digest_a)
    wrong_pin_registry.install(
        package("dependent", requires=(PackageRequirement("base", "c" * 64),)), digest=digest_b
    )
    with pytest.raises(ContentError, match="requires base"):
        wrong_pin_registry.resolve()

    missing_registry = ContentRegistry()
    missing_registry.install(dependent, digest=digest_b)
    with pytest.raises(ContentError, match="missing extension requirement"):
        missing_registry.resolve()

    collision_registry = ContentRegistry()
    collision_registry.install(base, digest=digest_a)
    collision_registry.install(package("other", skills=(skill,)), digest=digest_b)
    with pytest.raises(ContentError, match="provided by both"):
        collision_registry.resolve()


def test_package_validation_rejects_broken_generals_duplicate_ids_and_bad_digests() -> None:
    missing_skill = GeneralDef(
        "test.x",
        "测试武将",
        "群",
        4,
        (SkillId("test.missing"),),
        (),
    )
    with pytest.raises(ContentError, match="missing skills"):
        ContentRegistry().install(
            package("bad.general", generals=(missing_skill,)), digest="d" * 64
        )

    duplicate_general = GeneralDef("test.dup", "同名", "群", 4, (), ())
    with pytest.raises(ContentError, match="duplicate general"):
        ContentRegistry().install(
            package("bad.dup", generals=(duplicate_general, duplicate_general)), digest="d" * 64
        )

    duplicate_skill = SkillDef(SkillId("test.same"), "same")
    with pytest.raises(ContentError, match="duplicate skill"):
        ContentRegistry().install(
            package("bad.skills", skills=(duplicate_skill, duplicate_skill)), digest="d" * 64
        )

    with pytest.raises(ContentError, match="SHA-256"):
        ContentRegistry().install(package("bad.digest"), digest="not-a-digest")
    with pytest.raises(ContentError, match="name and a version"):
        ContentRegistry().install(ExtensionPackage(name="", version="1"), digest="d" * 64)


def test_content_snapshot_does_not_change_when_registry_is_extended_later() -> None:
    registry = ContentRegistry()
    first = SkillDef(SkillId("test.first"), "first")
    second = SkillDef(SkillId("test.second"), "second")
    registry.install(package("first", skills=(first,)), digest="1" * 64)
    snapshot = registry.resolve()
    registry.install(package("second", skills=(second,)), digest="2" * 64)
    assert snapshot.skill(SkillId("test.first")).display_name == "first"
    with pytest.raises(ContentError):
        snapshot.skill(SkillId("test.second"))
    assert {skill.id for skill in registry.resolve().skills} == {
        SkillId("test.first"),
        SkillId("test.second"),
    }
