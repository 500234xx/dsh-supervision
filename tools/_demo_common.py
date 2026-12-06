"""督办演示与初始化脚本共享工具：统一 ISC OAuth 登录、入口地址解析与真实通讯录代表名录。"""

import os
import re
import sys
import urllib3

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEMO_ISC_ORGS = [
    {
        "bizorg_id": "o12",
        "bizorg_name": "信息运维班",
        "bizorg_catlog": "2",
        "bizorg_code": "",
        "parent_bizorg_id": "o9",
        "bizorg_type": "班组",
        "sort_no": "1081",
    },
    {
        "bizorg_id": "o13",
        "bizorg_name": "通信运维一班",
        "bizorg_catlog": "2",
        "bizorg_code": "",
        "parent_bizorg_id": "o11",
        "bizorg_type": "班组",
        "sort_no": "1101",
    },
    {
        "bizorg_id": "o14",
        "bizorg_name": "中台运行建设组",
        "bizorg_catlog": "2",
        "bizorg_code": "",
        "parent_bizorg_id": "o9",
        "bizorg_type": "班组",
        "sort_no": "1082",
    },
    {
        "bizorg_id": "o15",
        "bizorg_name": "数据业务组",
        "bizorg_catlog": "2",
        "bizorg_code": "",
        "parent_bizorg_id": "o10",
        "bizorg_type": "班组",
        "sort_no": "1091",
    },
]

DEMO_ISC_USERS = [
    # 一、公司领导（新版通讯录代表 7 人）
    {"login_name": "zhangjinming", "real_name": "张津铭", "employ_no": "CQ10021", "position_name": "总经理、党委副书记（国网重庆数据中心主任）", "duty": "总经理", "bizorg_id": "o1", "extra_bizorg_id": "o2"},
    {"login_name": "tangweizhong", "real_name": "汤卫中", "employ_no": "CQ10022", "position_name": "党委书记、副总经理（国网重庆数据中心常务副主任）", "duty": "党委书记、副总经理", "bizorg_id": "o1", "extra_bizorg_id": ""},
    {"login_name": "zhengying", "real_name": "郑颖", "employ_no": "CQ10025", "position_name": "党委委员、纪委书记、工会主席", "duty": "纪委书记、工会主席", "bizorg_id": "o1", "extra_bizorg_id": ""},
    {"login_name": "xielujiang", "real_name": "谢禄江", "employ_no": "CQ10023", "position_name": "副总经理、党委委员（国网重庆数据中心副主任）", "duty": "副总经理", "bizorg_id": "o1", "extra_bizorg_id": ""},
    {"login_name": "songliping", "real_name": "宋丽萍", "employ_no": "CQ10026", "position_name": "总会计师、党委委员", "duty": "总会计师", "bizorg_id": "o1", "extra_bizorg_id": ""},
    {"login_name": "daicheng", "real_name": "戴诚", "employ_no": "CQ10024", "position_name": "总工程师、党委委员", "duty": "总工程师", "bizorg_id": "o1", "extra_bizorg_id": ""},
    {"login_name": "zhengyuanbing", "real_name": "郑元兵", "employ_no": "CQ10027", "position_name": "副总经理、党委委员", "duty": "副总经理", "bizorg_id": "o1", "extra_bizorg_id": ""},
    # 二、各职能部门与业务中心代表成员（含冲突按新版更新的 yikedeng、liyou）
    # 综合管理部（o2）
    {"login_name": "moting", "real_name": "莫婷", "employ_no": "CQ10101", "position_name": "综合管理部主任、党支部书记", "duty": "主任", "bizorg_id": "o2", "extra_bizorg_id": ""},
    {"login_name": "zhangju", "real_name": "张炬", "employ_no": "CQ10102", "position_name": "综合管理部副主任、本部分工会主席", "duty": "副主任", "bizorg_id": "o2", "extra_bizorg_id": ""},
    {"login_name": "panmeixi", "real_name": "潘美西", "employ_no": "CQ10103", "position_name": "保密及信访管理", "duty": "专责", "bizorg_id": "o2", "extra_bizorg_id": ""},
    {"login_name": "yintianle", "real_name": "殷天乐", "employ_no": "CQ10104", "position_name": "行政秘书", "duty": "专责", "bizorg_id": "o2", "extra_bizorg_id": ""},
    {"login_name": "zhangshiyun", "real_name": "张诗韵", "employ_no": "CQ10105", "position_name": "干部管理", "duty": "专责", "bizorg_id": "o2", "extra_bizorg_id": ""},
    {"login_name": "yikedeng", "real_name": "易剋燈", "employ_no": "CQ10005", "position_name": "综合管理部督办专责（借调）", "duty": "督办专责", "bizorg_id": "o2", "extra_bizorg_id": ""},
    # 技术发展部（o3）
    {"login_name": "zhangxing", "real_name": "张兴", "employ_no": "CQ10201", "position_name": "技术发展部主任、党支部书记", "duty": "主任", "bizorg_id": "o3", "extra_bizorg_id": ""},
    {"login_name": "huluona", "real_name": "胡洛娜", "employ_no": "CQ10202", "position_name": "技术发展部副主任", "duty": "副主任", "bizorg_id": "o3", "extra_bizorg_id": ""},
    {"login_name": "wuchongchong", "real_name": "伍冲翀", "employ_no": "CQ10203", "position_name": "技术发展部副主任", "duty": "副主任", "bizorg_id": "o3", "extra_bizorg_id": ""},
    {"login_name": "denglingli", "real_name": "邓灵莉", "employ_no": "CQ10204", "position_name": "通信项目管理", "duty": "专责", "bizorg_id": "o3", "extra_bizorg_id": ""},
    {"login_name": "ganyufang", "real_name": "甘玉芳", "employ_no": "CQ10205", "position_name": "信息通信计划管理", "duty": "专责", "bizorg_id": "o3", "extra_bizorg_id": ""},
    # 安全监察部（o4）
    {"login_name": "zhengwei", "real_name": "郑伟", "employ_no": "CQ10301", "position_name": "安全总监，安全监察部主任、党支部书记", "duty": "安全总监、主任", "bizorg_id": "o4", "extra_bizorg_id": ""},
    {"login_name": "xiangjiaxing", "real_name": "向加行", "employ_no": "CQ10302", "position_name": "安全监察部副主任", "duty": "副主任", "bizorg_id": "o4", "extra_bizorg_id": ""},
    {"login_name": "zhangjie", "real_name": "张杰", "employ_no": "CQ10303", "position_name": "网络与信息安全管理", "duty": "专责", "bizorg_id": "o4", "extra_bizorg_id": ""},
    {"login_name": "chenli", "real_name": "陈莉", "employ_no": "CQ10304", "position_name": "安全监督管理", "duty": "专责", "bizorg_id": "o4", "extra_bizorg_id": ""},
    # 党委党建部（o5）
    {"login_name": "chenfan", "real_name": "陈凡", "employ_no": "CQ10401", "position_name": "党委党建部主任、党支部书记、工会办主任", "duty": "主任", "bizorg_id": "o5", "extra_bizorg_id": ""},
    {"login_name": "liangshichen", "real_name": "梁诗晨", "employ_no": "CQ10402", "position_name": "党委党建部副主任、团委书记", "duty": "副主任", "bizorg_id": "o5", "extra_bizorg_id": ""},
    {"login_name": "zouyu", "real_name": "邹宇", "employ_no": "CQ10403", "position_name": "组织建设及团青管理", "duty": "专责", "bizorg_id": "o5", "extra_bizorg_id": ""},
    {"login_name": "lusiyu", "real_name": "卢思宇", "employ_no": "CQ10404", "position_name": "审计及执纪检查", "duty": "专责", "bizorg_id": "o5", "extra_bizorg_id": ""},
    {"login_name": "zhaoyulu", "real_name": "赵雨露", "employ_no": "CQ10405", "position_name": "党员教育及企业文化管理", "duty": "专责", "bizorg_id": "o5", "extra_bizorg_id": ""},
    # 财务资产部（o6）
    {"login_name": "liangtao", "real_name": "梁涛", "employ_no": "CQ10501", "position_name": "财务资产部主任、党支部书记", "duty": "主任", "bizorg_id": "o6", "extra_bizorg_id": ""},
    {"login_name": "tangyu", "real_name": "唐瑀", "employ_no": "CQ10502", "position_name": "总账报表及预算指标管理", "duty": "专责", "bizorg_id": "o6", "extra_bizorg_id": ""},
    {"login_name": "yangjiaorong", "real_name": "杨姣容", "employ_no": "CQ10503", "position_name": "往来管理", "duty": "专责", "bizorg_id": "o6", "extra_bizorg_id": ""},
    {"login_name": "liupeipei", "real_name": "刘沛沛", "employ_no": "CQ10504", "position_name": "工程资产核算及管理", "duty": "专责", "bizorg_id": "o6", "extra_bizorg_id": ""},
    {"login_name": "zhaoyuyan", "real_name": "赵语嫣", "employ_no": "CQ10505", "position_name": "成本报销及财税管理", "duty": "专责", "bizorg_id": "o6", "extra_bizorg_id": ""},
    # 调控中心（o7）
    {"login_name": "tianbojin", "real_name": "田博今", "employ_no": "CQ10601", "position_name": "调度控制（网安）中心主任、党支部副书记", "duty": "主任", "bizorg_id": "o7", "extra_bizorg_id": ""},
    {"login_name": "xuzhongyu", "real_name": "胥钟予", "employ_no": "CQ10602", "position_name": "调度控制（网安）中心党支部书记、副主任", "duty": "副主任", "bizorg_id": "o7", "extra_bizorg_id": ""},
    {"login_name": "youqilin", "real_name": "游奇琳", "employ_no": "CQ10603", "position_name": "通信方式管理", "duty": "专责", "bizorg_id": "o7", "extra_bizorg_id": ""},
    {"login_name": "zhoulanhua", "real_name": "周兰花", "employ_no": "CQ10604", "position_name": "信息方式管理", "duty": "专责", "bizorg_id": "o7", "extra_bizorg_id": ""},
    {"login_name": "wanke", "real_name": "万珂", "employ_no": "CQ10605", "position_name": "网络安全管理", "duty": "专责", "bizorg_id": "o7", "extra_bizorg_id": ""},
    {"login_name": "liyou", "real_name": "李由", "employ_no": "CQ10008", "position_name": "保密检查监测管理", "duty": "专责", "bizorg_id": "o7", "extra_bizorg_id": ""},
    # 数字业务服务中心（o8）
    {"login_name": "zhuoling", "real_name": "卓灵", "employ_no": "CQ10701", "position_name": "数字业务服务中心主任、党支部副书记", "duty": "主任", "bizorg_id": "o8", "extra_bizorg_id": ""},
    {"login_name": "wangwenjuan", "real_name": "王文娟", "employ_no": "CQ10702", "position_name": "数字业务服务中心党支部书记、副主任", "duty": "副主任", "bizorg_id": "o8", "extra_bizorg_id": ""},
    {"login_name": "liuchong", "real_name": "刘冲", "employ_no": "CQ10703", "position_name": "数字业务服务中心副主任、分工会主席", "duty": "副主任", "bizorg_id": "o8", "extra_bizorg_id": ""},
    {"login_name": "pengyunzhu", "real_name": "彭云竹", "employ_no": "CQ10704", "position_name": "业务运营管理", "duty": "专责", "bizorg_id": "o8", "extra_bizorg_id": ""},
    {"login_name": "yuanye", "real_name": "袁野", "employ_no": "CQ10705", "position_name": "业务运营管理", "duty": "专责", "bizorg_id": "o8", "extra_bizorg_id": ""},
    # 通信建设运维中心（o11）
    {"login_name": "zhangdao", "real_name": "张导", "employ_no": "CQ11001", "position_name": "通信建设运维中心主任、党支部副书记", "duty": "主任", "bizorg_id": "o11", "extra_bizorg_id": ""},
    {"login_name": "chenke", "real_name": "陈柯", "employ_no": "CQ11002", "position_name": "通信建设运维中心党支部书记、副主任", "duty": "副主任", "bizorg_id": "o11", "extra_bizorg_id": ""},
    {"login_name": "qinxiao", "real_name": "秦骁", "employ_no": "CQ11003", "position_name": "通信建设运维中心副主任、分工会主席", "duty": "副主任", "bizorg_id": "o11", "extra_bizorg_id": ""},
    {"login_name": "zuxueying", "real_name": "祖雪莹", "employ_no": "CQ11004", "position_name": "通信运行管理", "duty": "专责", "bizorg_id": "o11", "extra_bizorg_id": ""},
    {"login_name": "liuyuran", "real_name": "刘钰然", "employ_no": "CQ11005", "position_name": "通信工程管理", "duty": "专责", "bizorg_id": "o11", "extra_bizorg_id": ""},
    # 三、数字平台架构中心（o9 / 中台运行建设组 o14，代表骨干 10 人，含按新版更新的 shenzhenghua）
    {"login_name": "wangjizhe", "real_name": "王吉哲", "employ_no": "CQ10801", "position_name": "数字平台架构中心主任、党支部副书记", "duty": "主任", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "wulinxia", "real_name": "吴林霞", "employ_no": "CQ10802", "position_name": "数字平台架构中心党支部书记、副主任", "duty": "副主任", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "wangjian", "real_name": "王健", "employ_no": "CQ10803", "position_name": "数字平台架构中心副主任、分工会主席", "duty": "副主任", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "chenlu", "real_name": "陈露", "employ_no": "CQ10804", "position_name": "运行检修管理（数字化部挂职）", "duty": "专责", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "gonglihuiqian", "real_name": "龚黎慧倩", "employ_no": "CQ10805", "position_name": "基础平台管理", "duty": "专责", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "luosang", "real_name": "罗桑", "employ_no": "CQ10806", "position_name": "安全及培训管理", "duty": "专责", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "yili", "real_name": "易力", "employ_no": "CQ10807", "position_name": "中台运行建设组班员", "duty": "班员", "bizorg_id": "o9", "extra_bizorg_id": "o14"},
    {"login_name": "wangshasha", "real_name": "汪莎莎", "employ_no": "CQ10808", "position_name": "中台运行建设组班员", "duty": "班员", "bizorg_id": "o9", "extra_bizorg_id": "o14"},
    {"login_name": "daiyuchen", "real_name": "戴雨辰", "employ_no": "CQ10809", "position_name": "中台运行建设组班员", "duty": "班员", "bizorg_id": "o9", "extra_bizorg_id": "o14"},
    {"login_name": "shenzhenghua", "real_name": "沈正华", "employ_no": "CQ10009", "position_name": "中台运行建设组班员", "duty": "班员", "bizorg_id": "o9", "extra_bizorg_id": "o14"},
    # 四、数据资产运营中心（o10 / 数据业务组 o15，代表骨干 10 人，含按新版更新的 dengjunlin）
    {"login_name": "duanli", "real_name": "段立", "employ_no": "CQ10901", "position_name": "数据资产运营中心主任、党支部副书记", "duty": "主任", "bizorg_id": "o10", "extra_bizorg_id": ""},
    {"login_name": "zhuyunyou", "real_name": "朱韵攸", "employ_no": "CQ10902", "position_name": "数据资产运营中心党支部书记、副主任", "duty": "副主任", "bizorg_id": "o10", "extra_bizorg_id": ""},
    {"login_name": "liumeichuan", "real_name": "刘美川", "employ_no": "CQ10903", "position_name": "数据资产运营中心副主任、分工会主席", "duty": "副主任", "bizorg_id": "o10", "extra_bizorg_id": ""},
    {"login_name": "caowenzhong", "real_name": "曹文忠", "employ_no": "CQ10904", "position_name": "数据应用管理", "duty": "专责", "bizorg_id": "o10", "extra_bizorg_id": ""},
    {"login_name": "piyuxi", "real_name": "皮羽茜", "employ_no": "CQ10905", "position_name": "数据监测管理", "duty": "专责", "bizorg_id": "o10", "extra_bizorg_id": ""},
    {"login_name": "likeyi", "real_name": "李柯沂", "employ_no": "CQ10906", "position_name": "数据运营管理", "duty": "专责", "bizorg_id": "o10", "extra_bizorg_id": ""},
    {"login_name": "yanghui", "real_name": "杨慧", "employ_no": "CQ10907", "position_name": "安全及培训管理", "duty": "专责", "bizorg_id": "o10", "extra_bizorg_id": ""},
    {"login_name": "zhangzekun", "real_name": "张泽坤", "employ_no": "CQ10908", "position_name": "数据业务组班员", "duty": "班员", "bizorg_id": "o10", "extra_bizorg_id": "o15"},
    {"login_name": "tonglei", "real_name": "童磊", "employ_no": "CQ10909", "position_name": "数据业务组班员", "duty": "班员", "bizorg_id": "o10", "extra_bizorg_id": "o15"},
    {"login_name": "dengjunlin", "real_name": "邓钧霖", "employ_no": "CQ10004", "position_name": "数据业务组班员（智能体平台系统管理员）", "duty": "系统管理员", "bizorg_id": "o10", "extra_bizorg_id": "o2"},
    # 五、完整保留原 13 名非冲突初始联调账号（零删除、全启用）
    {"login_name": "heyingchun", "real_name": "何迎春", "employ_no": "CQ10001", "position_name": "信息通信分公司总经理", "duty": "总经理", "bizorg_id": "o1", "extra_bizorg_id": "o2"},
    {"login_name": "hechuang", "real_name": "何闯", "employ_no": "CQ10002", "position_name": "信息通信分公司副总经理", "duty": "副总经理", "bizorg_id": "o1", "extra_bizorg_id": ""},
    {"login_name": "huangzhengjie", "real_name": "黄正杰", "employ_no": "CQ10003", "position_name": "信息通信分公司副总经理", "duty": "副总经理", "bizorg_id": "o1", "extra_bizorg_id": ""},
    {"login_name": "lidehui", "real_name": "李德辉", "employ_no": "CQ10006", "position_name": "技术发展部主任", "duty": "主任", "bizorg_id": "o3", "extra_bizorg_id": ""},
    {"login_name": "liwenxin", "real_name": "李文鑫", "employ_no": "CQ10007", "position_name": "技术发展部专责", "duty": "专责", "bizorg_id": "o3", "extra_bizorg_id": ""},
    {"login_name": "zhouhang", "real_name": "周航", "employ_no": "CQ10010", "position_name": "通信运维一班专责", "duty": "专责", "bizorg_id": "o13", "extra_bizorg_id": ""},
    {"login_name": "chenyu", "real_name": "陈宇", "employ_no": "CQ10011", "position_name": "安全监察部主任", "duty": "主任", "bizorg_id": "o4", "extra_bizorg_id": ""},
    {"login_name": "wangrui", "real_name": "王睿", "employ_no": "CQ10012", "position_name": "安全监察部网络安全专责", "duty": "专责", "bizorg_id": "o4", "extra_bizorg_id": ""},
    {"login_name": "linjing", "real_name": "林静", "employ_no": "CQ10013", "position_name": "信息运维班云平台专责", "duty": "专责", "bizorg_id": "o12", "extra_bizorg_id": ""},
    {"login_name": "chengxiao", "real_name": "程晓", "employ_no": "CQ10014", "position_name": "数字平台架构中心专责", "duty": "专责", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "wangzhaohui", "real_name": "王昭辉", "employ_no": "CQ10015", "position_name": "数字平台架构中心专责", "duty": "专责", "bizorg_id": "o9", "extra_bizorg_id": ""},
    {"login_name": "waibuce", "real_name": "张外", "employ_no": "XH20001", "position_name": "星河供电公司综合管理部专责", "duty": "专责", "bizorg_id": "o21", "extra_bizorg_id": ""},
    {"login_name": "zhoumin", "real_name": "周敏", "employ_no": "CQ20002", "position_name": "星河供电公司运行检修部专责", "duty": "专责", "bizorg_id": "o22", "extra_bizorg_id": ""},
]


def resolve_origin(argv: list[str] | None = None) -> str:
    """从命令行首参或环境变量 DSH_PUBLIC_ORIGIN 解析统一入口地址（V3 默认 :31081）。"""
    args = sys.argv if argv is None else argv
    raw = args[1] if len(args) > 1 else os.environ.get("DSH_PUBLIC_ORIGIN", "http://127.0.0.1:31081")
    return raw.rstrip("/")


def require_env_pass(primary: str = "DSH_DEMO_PASS", fallback: str = "") -> str:
    """从环境变量读取账号口令（严守底座红线 02：仓内零明文口令留存，缺失时 Fail-Loud 退出）。"""
    val = (os.environ.get(primary) or (os.environ.get(fallback) if fallback else "") or "").strip()
    if not val:
        hint = f"{primary}（或 {fallback}）" if fallback else primary
        raise SystemExit(f"缺少口令环境变量 {hint}，请显式传入环境变量后再执行")
    return val


def login(
    origin: str,
    username: str,
    password: str,
    *,
    service: str = "supervision",
) -> requests.Session:
    """兼容 ISC OAuth2.0 / CAS 3.0 cas_direct / 本地表单三种模式的统一登录会话预热。"""
    from urllib.parse import urljoin

    base = origin.rstrip("/")
    s = requests.Session()
    s.trust_env = False
    s.verify = False
    r = s.get(f"{base}/hub/login", timeout=30)
    hidden = dict(re.findall(r'<input[^>]+type="hidden"[^>]+name="([^"]+)"[^>]+value="([^"]*)"', r.text))
    if not hidden:
        hidden = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', r.text))

    if "isc_sso/oauth2.0/authorize" in r.url or "isc_sso/login" in r.url:
        r_post = s.post(
            r.url,
            data={"login_name": username, "username": username, "password": password, **hidden},
            timeout=30,
            allow_redirects=False,
        )
        assert "账号或口令错误" not in r_post.text and "已停用" not in r_post.text, f"ISC 登录失败: {username}"
        cb_url = r_post.headers.get("Location") or r_post.headers.get("location") or ""
        assert cb_url, f"ISC 未返回回调地址 ({username}): {r_post.status_code}"
        if cb_url.startswith("/"):
            cb_url = urljoin(r.url, cb_url)
        if "#" in cb_url and "ticket=" in cb_url:
            frag = cb_url.split("#", 1)[1]
            cb_base = cb_url.split("#", 1)[0]
            r_cb = s.get(f"{cb_base}?{frag}", timeout=30, allow_redirects=False)
        else:
            r_cb = s.get(cb_url, timeout=30, allow_redirects=False)
        assert r_cb.status_code in (200, 302, 303), f"Hub SSO 回调失败 ({username}): {r_cb.status_code}"
    else:
        r_post = s.post(
            r.url,
            data={"username": username, "password": password, **hidden},
            headers={"Origin": base, "Referer": r.url},
            timeout=30,
            allow_redirects=False,
        )
        assert r_post.status_code in (200, 302, 303), f"Hub 登录失败 ({username}): {r_post.status_code}"

    r_plat = s.get(f"{base}/services/platform/oauth_login", timeout=30, allow_redirects=True)
    assert r_plat.status_code == 200, f"platform OAuth 回跳失败 ({username}): {r_plat.status_code}"
    if service != "platform":
        r_svc = s.get(f"{base}/services/{service}/oauth_login", timeout=30, allow_redirects=True)
        if r_svc.status_code == 404:
            r_svc = s.get(f"{base}/services/platform/apps/{service}/healthz", timeout=30)
        assert r_svc.status_code == 200, f"{service} 会话预热失败 ({username}): {r_svc.status_code}"
    s.headers.update({"Origin": base, "Referer": f"{base}/"})
    return s


def resolve_supervision_api(origin: str, session: requests.Session | None = None) -> str:
    """自动识别模式 A（托管一体包 /services/platform/apps/supervision/api）与模式 B（叠加 /services/supervision/api）。"""
    explicit = os.environ.get("DSH_SUPERVISION_API", "").strip()
    if explicit:
        return explicit.rstrip("/")
    base = origin.rstrip("/")
    probe = session or requests.Session()
    if session is None:
        probe.trust_env = False
        probe.verify = False
    for prefix in (f"{base}/services/platform/apps/supervision", f"{base}/services/supervision"):
        try:
            r = probe.get(f"{prefix}/healthz", timeout=10)
            if r.status_code == 200:
                return f"{prefix}/api"
        except requests.RequestException:
            continue
    return f"{base}/services/platform/apps/supervision/api"
