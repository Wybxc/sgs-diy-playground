"""武将内容目录：每个模块以类描述一名真实武将及其全部已实现技能。

本目录位于 ``sgs`` 模拟器包之外。核心运行时只认识编译后的 ``SkillDef`` /
``GeneralDef`` 与摘要锁，不认识这里的任何类名；新增武将不需要修改引擎或装载器。
文件由可信 Python 扩展机制载入，不是安全沙箱。
"""

from sgs.rules.sdk import ExtensionPackage

from .cao_cao import CaoCao
from .da_qiao import DaQiao
from .diao_chan import DiaoChan
from .gan_ning import GanNing
from .guan_yu import GuanYu
from .guo_jia import GuoJia
from .hua_tuo import HuaTuo
from .huang_gai import HuangGai
from .huang_yue_ying import HuangYueYing
from .liu_bei import LiuBei
from .lu_xun import LuXun
from .lv_bu import LvBu
from .lv_meng import LvMeng
from .ma_chao import MaChao
from .si_ma_yi import SiMaYi
from .sun_quan import SunQuan
from .sun_shang_xiang import SunShangXiang
from .xia_hou_dun import XiahouDun
from .xu_chu import XuChu
from .zhang_fei import ZhangFei
from .zhang_liao import ZhangLiao
from .zhao_yun import ZhaoYun
from .zhen_ji import ZhenJi
from .zhou_yu import ZhouYu
from .zhuge_liang import ZhugeLiang

PACKAGE_NAME = "sgs.fixture.standard-skills"
PACKAGE_VERSION = "generals-as-classes-v23"
DECLARED_CARDS = ("杀", "闪", "桃", "无中生有")

SGS_EXTENSION = ExtensionPackage.from_generals(
    name=PACKAGE_NAME,
    version=PACKAGE_VERSION,
    generals=(
        CaoCao,
        GuanYu,
        ZhangFei,
        ZhangLiao,
        SunQuan,
        XiahouDun,
        HuangGai,
        HuangYueYing,
        GanNing,
        LuXun,
        LvMeng,
        ZhouYu,
        HuaTuo,
        ZhenJi,
        DiaoChan,
        LiuBei,
        LvBu,
        MaChao,
        SiMaYi,
        ZhaoYun,
        SunShangXiang,
        XuChu,
        GuoJia,
        ZhugeLiang,
        DaQiao,
    ),
    cards=DECLARED_CARDS,
)

__all__ = [
    "DECLARED_CARDS",
    "PACKAGE_NAME",
    "PACKAGE_VERSION",
    "SGS_EXTENSION",
    "CaoCao",
    "DaQiao",
    "DiaoChan",
    "GanNing",
    "GuanYu",
    "GuoJia",
    "HuaTuo",
    "HuangGai",
    "HuangYueYing",
    "LiuBei",
    "LuXun",
    "LvBu",
    "LvMeng",
    "MaChao",
    "SiMaYi",
    "SunQuan",
    "SunShangXiang",
    "XiahouDun",
    "XuChu",
    "ZhangFei",
    "ZhangLiao",
    "ZhaoYun",
    "ZhenJi",
    "ZhouYu",
    "ZhugeLiang",
]
