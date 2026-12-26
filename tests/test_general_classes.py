from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

import sgs
from generals import (
    CaoCao,
    DaQiao,
    DiaoChan,
    GanNing,
    GuanYu,
    GuoJia,
    HuangGai,
    HuangYueYing,
    HuaTuo,
    LiuBei,
    LuXun,
    LvBu,
    LvMeng,
    MaChao,
    SiMaYi,
    SunQuan,
    SunShangXiang,
    XiahouDun,
    XuChu,
    ZhangFei,
    ZhangLiao,
    ZhaoYun,
    ZhenJi,
    ZhouYu,
    ZhugeLiang,
)
from sgs.rules.authoring import BoundPlayer
from sgs.rules.fixture.package import GENERALS_DIRECTORY, fixture_bundle, fixture_digest
from sgs.rules.sdk import (
    ContentError,
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    active,
    modifier,
    trigger,
)

ROOT = Path(__file__).resolve().parents[1]


def test_builtin_generals_are_one_class_each_outside_the_simulator_package() -> None:
    simulator = Path(sgs.__file__).resolve().parent
    assert GENERALS_DIRECTORY == ROOT / "generals"
    assert not GENERALS_DIRECTORY.is_relative_to(simulator)
    assert not (simulator / "generals").exists()

    classes = (
        CaoCao,
        GuanYu,
        ZhangFei,
        SunQuan,
        XiahouDun,
        HuangGai,
        HuangYueYing,
        ZhouYu,
        HuaTuo,
        ZhenJi,
        DiaoChan,
        LiuBei,
        LvBu,
        MaChao,
        SiMaYi,
        ZhangLiao,
        ZhaoYun,
        SunShangXiang,
        GanNing,
        LuXun,
        LvMeng,
        XuChu,
        GuoJia,
        ZhugeLiang,
        DaQiao,
    )
    assert all(issubclass(general, General) for general in classes)
    assert [(general.name, general.id, general.max_health) for general in classes] == [
        ("曹操", "standard.cao_cao", 4),
        ("关羽", "standard.guan_yu", 4),
        ("张飞", "standard.zhang_fei", 4),
        ("孙权", "standard.sun_quan", 4),
        ("夏侯惇", "standard.xia_hou_dun", 4),
        ("黄盖", "standard.huang_gai", 4),
        ("黄月英", "standard.huang_yue_ying", 3),
        ("周瑜", "standard.zhou_yu", 3),
        ("华佗", "standard.hua_tuo", 3),
        ("甄姬", "standard.zhen_ji", 3),
        ("貂蝉", "standard.diao_chan", 3),
        ("刘备", "standard.liu_bei", 4),
        ("吕布", "standard.lv_bu", 4),
        ("马超", "standard.ma_chao", 4),
        ("司马懿", "standard.si_ma_yi", 3),
        ("张辽", "standard.zhang_liao", 4),
        ("赵云", "standard.zhao_yun", 4),
        ("孙尚香", "standard.sun_shang_xiang", 3),
        ("甘宁", "standard.gan_ning", 4),
        ("陆逊", "standard.lu_xun", 3),
        ("吕蒙", "standard.lv_meng", 4),
        ("许褚", "standard.xu_chu", 4),
        ("郭嘉", "standard.guo_jia", 3),
        ("诸葛亮", "standard.zhuge_liang", 3),
        ("大乔", "standard.da_qiao", 3),
    ]

    bundle = fixture_bundle()
    assert {general.name for general in bundle.generals} == {general.name for general in classes}
    assert len(bundle.packages) == 1
    assert bundle.packages[0].digest == fixture_digest()
    assert bundle.version.endswith(f"#{fixture_digest()}")
    assert bundle.packages[0].version == "generals-as-classes-v17"

    skill_ids = {skill.id for skill in bundle.skills}
    for general in classes:
        compiled = general.compile()
        assert set(compiled.definition.skills).issubset(skill_ids)
        for skill in compiled.skills:
            assert skill.id in compiled.definition.skills
            assert any(
                capability is not None
                for capability in (
                    skill.triggers,
                    skill.modifiers,
                    skill.view_as,
                    skill.active,
                    skill.target_rules,
                    skill.response_rules,
                    skill.response_assists,
                    skill.recovery_rules,
                )
            )


def test_each_general_module_declares_exactly_one_top_level_general_class() -> None:
    modules = sorted(GENERALS_DIRECTORY.glob("*.py"))
    names = [path.name for path in modules]
    assert names == [
        "__init__.py",
        "cao_cao.py",
        "da_qiao.py",
        "diao_chan.py",
        "gan_ning.py",
        "guan_yu.py",
        "guo_jia.py",
        "hua_tuo.py",
        "huang_gai.py",
        "huang_yue_ying.py",
        "liu_bei.py",
        "lu_xun.py",
        "lv_bu.py",
        "lv_meng.py",
        "ma_chao.py",
        "si_ma_yi.py",
        "sun_quan.py",
        "sun_shang_xiang.py",
        "xia_hou_dun.py",
        "xu_chu.py",
        "zhang_fei.py",
        "zhang_liao.py",
        "zhao_yun.py",
        "zhen_ji.py",
        "zhou_yu.py",
        "zhuge_liang.py",
    ]
    for path in modules:
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
        assert len(classes) == 1, path.name
        assert [ast.unparse(base) for base in classes[0].bases] == ["General"], path.name
        functions = {
            node.name
            for node in classes[0].body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        # The only methods are decorated capabilities of this general; shared
        # helpers or standalone skill functions do not live outside the class.
        decorated = {
            node.name
            for node in classes[0].body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.decorator_list
        }
        assert functions == decorated, path.name


def test_package_is_assembled_from_classes_without_a_skill_registry() -> None:
    package = ExtensionPackage.from_generals(
        name="test.classes",
        version="1",
        generals=(ZhangFei, SunQuan),
        cards=("杀",),
    )
    assert tuple(general.name for general in package.generals) == ("张飞", "孙权")
    assert {skill.display_name for skill in package.skills} == {"咆哮", "制衡", "救援"}
    assert all(
        skill.id in package.generals[0].skills or skill.id in package.generals[1].skills
        for skill in package.skills
    )
    # Zhang Fei's locked modifier is declared by a method on his class and is
    # frozen during compilation, rather than stored in a separate skill table.
    compiled = ZhangFei.compile()
    modifier_skill = next(skill for skill in compiled.skills if skill.display_name == "咆哮")
    assert len(modifier_skill.modifiers) == 1
    assert modifier_skill.modifiers[0].key == "strike_limit"
    registry = ContentRegistry()
    registry.install(package, digest="a" * 64)
    assert registry.resolve().general("张飞").skills == ("standard.paoxiao",)


def test_legacy_general_author_interfaces_are_removed_from_public_facades() -> None:
    import sgs.rules.authoring as authoring
    import sgs.rules.sdk as sdk

    for removed in ("active_offers", "active_execute", "ActiveOffer", "ViewContext"):
        assert not hasattr(authoring, removed), removed
        assert not hasattr(sdk, removed), removed
    # Low-level contexts stay inside domain for engine/invocation tests, not as
    # General method parameters or authoring-facade exports.
    for low_level in ("RuleContext", "SkillContext"):
        assert not hasattr(authoring, low_level), low_level
    assert hasattr(sdk, "active") and hasattr(authoring, "active")
    # Runtime tables use an internal request record; no legacy enumeration
    # method or offer symbol remains reachable even on internal modules.
    from sgs.rules.sdk import types as sdk_types

    assert not hasattr(sdk.RuleBook, "active_offers")
    assert hasattr(sdk.RuleBook, "active_requests")
    assert not hasattr(sdk_types, "ActiveOffer")
    assert not Path(__file__).resolve().parents[1].joinpath("src/sgs/rules/domain/view.py").exists()


def test_from_generals_rejects_plain_values_that_are_not_general_classes() -> None:
    with pytest.raises(TypeError, match="not a General subclass"):
        ExtensionPackage.from_generals(name="bad", version="1", generals=("关羽",))


def test_compiler_reports_missing_metadata_invalid_modifiers_and_mismatched_halves() -> None:
    class MissingHealth(General):
        id = "test.missing_health"
        name = "compile-only"
        faction = "test"

    with pytest.raises(ContentError, match="max_health"):
        MissingHealth.compile()

    class BadModifier(General):
        id = "test.bad_modifier"
        name = "compile-only"
        faction = "test"
        max_health = 4

        @modifier("test.bad_modifier.skill", "compile-only")
        def broken() -> object:
            return 42

    with pytest.raises(ContentError, match="ModifierSpec"):
        BadModifier.compile()

    class SyncActive(General):
        id = "test.sync_active"
        name = "compile-only"
        faction = "test"
        max_health = 4

        @active(
            "test.sync_active.skill",
            "compile-only",
            offer="not async",
            when=lambda self: True,
        )
        def bare(self: BoundPlayer) -> None:
            del self

    with pytest.raises(ContentError, match="active skill handler must be async"):
        SyncActive.compile()

    class WrongHalfKind(General):
        id = "test.wrong_half"
        name = "compile-only"
        faction = "test"
        max_health = 4

        @trigger("test.wrong_half.skill", "compile-only", "any.time")
        def not_async(self) -> None:
            return None

    with pytest.raises(ContentError, match="must be async"):
        WrongHalfKind.compile()


def test_compiler_binds_all_declared_skills_of_one_class_and_rejects_double_tagging() -> None:
    class TwoCapabilities(General):
        id = "test.two_capabilities"
        name = "compile-only"
        faction = "test"
        max_health = 4

        @modifier("test.alpha", "alpha")
        def alpha() -> ModifierSpec:
            return ModifierSpec("test.key", 0, 0, ModifierOp.ADD, 2, "alpha")

        @trigger("test.beta", "beta", "test.timing", priority=3)
        async def beta(self: BoundPlayer, event: Any) -> None:
            del self, event

    compiled = TwoCapabilities.compile()
    assert [skill.display_name for skill in compiled.skills] == ["alpha", "beta"]
    alpha, beta = compiled.skills
    assert alpha.modifiers[0].value == 2
    assert beta.triggers[0].timing == "test.timing"
    assert beta.triggers[0].priority == 3

    with pytest.raises(ContentError, match="only one skill capability"):
        trigger("test.alpha", "alpha", "other")(TwoCapabilities.alpha)

    with pytest.raises(ContentError, match="abstract authoring base"):
        General.compile()
