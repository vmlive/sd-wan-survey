from decimal import Decimal, ROUND_CEILING

# Base traffic per active endpoint, in Mbps. These are planning assumptions.
CASES = {
    "commerce": ("跨境电商", "店铺运营、商品上架、订单处理", "shop", "0.8"),
    "live": ("海外直播", "直播带货、视频内容推流", "video", "8"),
    "office": ("跨境办公", "远程协作、会议、分支互联", "office", "1.5"),
    "cloud": ("海外系统访问", "访问海外 SaaS、ERP 或云服务器", "cloud", "1"),
    "media": ("社媒营销", "海外社媒运营、内容发布与素材上传", "chat", "1.5"),
    "messaging": ("WhatsApp Business", "企业账号日常运营、客服与客户沟通", "chat", "0.5"),
    "branch": ("海外分支互联", "总部、海外办公室或仓库组网", "globe", "1.5"),
    "payments": ("支付与收款后台", "跨境收款、对账与财务协作", "office", "0.8"),
    "other": ("其他场景", "按实际业务描述网络用途", "more", "1.5"),
}

REGIONS = {
    "hk": "中国香港", "sg": "新加坡（AI 线路）", "jp": "日本", "kr": "韩国", "tw": "中国台湾",
    "us": "美国", "ca": "加拿大", "gb": "英国", "de": "德国（法兰克福）",
    "fr": "法国", "nl": "荷兰", "au": "澳大利亚", "id": "印度尼西亚",
    "my": "马来西亚", "th": "泰国", "vn": "越南", "ae": "阿联酋（迪拜）",
    "br": "巴西", "mx": "墨西哥", "za": "南非（约翰内斯堡）", "in": "印度", "co": "哥伦比亚",
}
MARKETS = {
    "east-asia": ("东亚", ("hk", "jp", "kr", "tw")),
    "southeast-asia": ("东南亚", ("sg", "my", "id", "th", "vn")),
    "north-america": ("北美", ("us", "ca", "mx")),
    "europe": ("欧洲", ("de", "gb", "fr", "nl")),
    "oceania": ("大洋洲", ("au",)),
    "other": ("其他市场", ("ae", "br", "za", "in", "co")),
}
PRICE_BANDS = ((5, 10), (11, 20), (21, 30), (31, 50), (51, 99))
IP_OPTIONS = {"standard": "普通出口", "static": "固定公网 IP",
              "native": "原生住宅 IP", "unsure": "尚未确认"}


ANSWERS = {
    "overseas": {"none": "无海外站点", "existing": "已有海外站点",
                 "planned": "计划建设", "unknown": "未确认"},
    "layout": {"alternatives": "单落地，多地区比价", "multi": "多地同时落地",
               "unknown": "待设计"},
    "site_profile": {"similar": "各站规模相近", "varied": "各站负载差异较大",
                     "unknown": "尚未确认"},
    "purpose": {"internet": "海外互联网访问", "private": "分支或私有云互联",
                "both": "互联网与私网均需要", "unknown": "未确认"},
    "redundancy": {"standard": "单线路可接受", "backup": "需要备用线路／双链路",
                   "unknown": "未确认"},
    "video_quality": {"hd": "高清 720p", "fhd": "全高清 1080p", "uhd": "4K", "unknown": "尚未确认"},
    "fixed": {"yes": "需要固定地址／白名单", "no": "不要求固定", "unknown": "尚未确认"},
    "dedicated": {"yes": "需要独享出口", "no": "允许共享", "unknown": "尚未确认"},
    "ip_evidence": {"document": "平台书面要求已核实", "customer": "客户明确提出",
                    "pending": "待向客户或平台核实"},
    "sensitive": {"yes": "涉及相关数据", "no": "已确认不涉及", "unknown": "尚未确认"},
    "review": {"done": "合规负责人已确认适用流程完成", "pending": "尚未完成",
               "unknown": "尚未确认"},
    "localization": {"required": "有要求，方案待核对", "reviewed": "有要求，合规负责人已核对",
                     "none": "已确认暂无额外要求", "unknown": "尚未确认"},
}
DATA_TYPES = {"personal": "个人信息", "transactions": "交易或支付数据",
              "customer": "客户或业务数据", "other": "其他受管理的数据", "unknown": "类型待确认"}
SYMPTOMS = {"latency": "时延或抖动", "interruption": "卡顿或中断", "access": "登录或网络异常",
            "wrong_region": "出口地区不符合要求", "capacity": "带宽不足"}
LIVE_RATES = {"hd": 10, "fhd": 15, "uhd": 30, "unknown": 15}


def selected_cases(form):
    return form.get("scenarios") or [form["case"], *form.get("additional", [])]


def validate_survey(data):
    def choice(name, options, default=None):
        value = data.get(name, default)
        if value not in options:
            raise ValueError("请检查问卷中的选择项，必填问题可选择「尚未确认」。")
        return value

    def choices(name, options):
        values = list(dict.fromkeys(data.getlist(name)))
        if any(value not in options for value in values):
            raise ValueError("请检查问卷中的多选项。")
        return values

    def text_field(name, limit, label, required=False):
        value = data.get(name, "").strip()
        if len(value) > limit or (required and not value):
            raise ValueError(f"请检查「{label}」，最多 {limit} 字，必填项须填写。")
        return value

    def number(name, maximum, label, minimum=0, default=None):
        raw = data.get(name, "").strip()
        if not raw and default is not None:
            return default
        if not raw or not raw.isascii() or not raw.isdecimal() or len(raw) > 6:
            raise ValueError(f"请检查「{label}」，可填 {minimum}–{maximum} 的整数。")
        value = int(raw)
        if not minimum <= value <= maximum:
            raise ValueError(f"请检查「{label}」，可填 {minimum}–{maximum} 的整数。")
        return value

    scenarios = choices("scenarios", CASES)
    legacy = not scenarios and "case" in data
    if legacy:
        primary = choice("case", CASES)
        scenarios = [primary, *(item for item in choices("additional", CASES) if item != primary)]
    if not scenarios:
        raise ValueError("请至少选择一个应用场景。")
    markets = [data.get(name, "") for name in ("market", "market_2", "market_3")]
    markets = list(dict.fromkeys(item for item in markets if item))
    destinations = choices("destinations", REGIONS)
    if any(item not in MARKETS for item in markets):
        raise ValueError("请选择有效的目标市场。")
    if not destinations and not markets:
        raise ValueError("请选择目标市场或至少一个候选落地地区。")
    explicit_destinations = bool(destinations)
    if not destinations:
        destinations = list(dict.fromkeys(
            region for item in markets for region in MARKETS[item][1]
        ))

    values = {
        name: choice(name, options, "unknown")
        for name, options in ANSWERS.items()
        if name not in ("review", "ip_evidence", "video_quality")
    }
    ip = choice("ip", IP_OPTIONS)
    values["ip_evidence"] = choice("ip_evidence", ANSWERS["ip_evidence"], "pending") if ip == "native" else ""
    values["review"] = choice("review", ANSWERS["review"], "unknown") if values["sensitive"] != "no" else ""
    values["data_types"] = choices("data_types", DATA_TYPES) if values["sensitive"] == "yes" else []
    if values["sensitive"] == "yes" and not values["data_types"]:
        raise ValueError("请勾选涉及的数据类型，可选择「类型待确认」。")

    live_required = "live" in scenarios
    streams = number("streams", 10000, "单站并发推流路数", minimum=int(live_required),
                     default=None if live_required else 0)
    values["video_quality"] = choice("video_quality", ANSWERS["video_quality"], "unknown") if streams else ""
    values.update(
        extra_sites=text_field("extra_sites", 200, "其他接入城市与各站规模"),
        platforms=text_field("platforms", 180, "业务平台或系统"),
        target_countries=text_field("target_countries", 180, "目标国家 / 地区"),
        overseas_cities=text_field("overseas_cities", 150, "海外站点城市",
                                   values["overseas"] in ("existing", "planned")) if
            values["overseas"] in ("existing", "planned") else "",
        peak_window=text_field("peak_window", 80, "高峰时间"),
        current_network=text_field("current_network", 160, "现用线路与出口"),
        delivery=text_field("delivery", 100, "开通时间与预算"),
        data_notes=text_field("data_notes", 160, "合规交接说明"),
        symptoms=choices("symptoms", SYMPTOMS),
        meetings=number("meetings", 10000, "单站并发视频会议终端", default=0),
        transfer_gb=number("transfer_gb", 100000, "上传数据量", default=0),
        upload_window=number("upload_window", 10080, "上传时限", default=0),
        observed=number("observed", 100000, "实测带宽峰值", default=0),
        latency=number("latency", 10000, "最大可接受往返时延", default=0),
        streams=streams,
    )
    if values["upload_window"] and not values["transfer_gb"]:
        raise ValueError("填写上传时限时，请同时填写对应的上传数据量。")
    if values["layout"] == "multi" and (not explicit_destinations or len(destinations) < 2):
        raise ValueError("多地同时落地时，请明确勾选至少两个落地地区。")
    if legacy:
        counts = {"concurrent": number("concurrent", 10000, "单站其他峰值并发人数")}
        if not any((counts["concurrent"], streams, values["meetings"],
                    values["observed"], values["transfer_gb"])):
            raise ValueError("请至少提供一项带宽测算依据。")
    else:
        peak = number("peak_terminals", 10000, "单站峰值在线终端数", 1)
        total = number("terminal_count", 10000, "单站预计接入终端总数", 1, default=0)
        if total and total < peak:
            raise ValueError("预计接入终端总数不能少于峰值在线终端数。")
        if values["meetings"] > peak:
            raise ValueError("并发会议终端数不能超过单站峰值在线终端数。")
        counts = {"peak_terminals": peak, "terminal_count": total}
    return dict(
        scenarios=scenarios, market=markets[0] if markets else "", markets=markets,
        explicit_destinations=explicit_destinations, destinations=destinations,
        company=text_field("company", 80, "客户企业名称"),
        origin=text_field("origin", 80, "客户接入城市", True),
        notes=text_field("notes", 500, "补充说明", "other" in scenarios),
        sites=number("sites", 1000, "接入点数量", 1),
        baseline=number("baseline", 10000, "单站最低带宽", default=0),
        ip=ip, ip_count=number("ip_count", 1000, "住宅 IP 数量", 1) if ip == "native" else 0,
        **counts,
        **values,
    )


def estimate(form, rates):
    cases = selected_cases(form)
    # Devices may use several ordinary applications simultaneously. Count each once
    # at the largest ordinary scenario's allowance, with extra reserves for heavy traffic.
    terminal_rate = max((Decimal(CASES[key][3]) for key in cases if key != "live"),
                        default=Decimal("1.5"))
    terminal_count = form["peak_terminals"] if "peak_terminals" in form else form["concurrent"]
    base = terminal_rate * terminal_count
    live = form["streams"] * LIVE_RATES.get(form["video_quality"], 0)
    meeting = form["meetings"] * 3
    transfer = (Decimal(form["transfer_gb"]) * 8000 / (60 * form["upload_window"])
                if form["upload_window"] else Decimal(0))
    workload = max(base + live + meeting + transfer, form["observed"])
    required = max(form["baseline"], int((workload * Decimal("1.25")).to_integral_value(
        rounding=ROUND_CEILING
    )))
    bandwidth = max(PRICE_BANDS[0][0], required)
    band = next(((lower, upper) for lower, upper in PRICE_BANDS if lower <= bandwidth <= upper), None)
    compliance = []
    if form["sensitive"] == "unknown":
        compliance.append("需确认跨境链路承载的数据类型。")
    if form["sensitive"] == "yes" and form["review"] != "done":
        compliance.append("涉及相关数据，需由客户合规负责人核对适用的数据出境流程。")
    if form["sensitive"] == "yes" and "unknown" in form["data_types"]:
        compliance.append("涉及的数据类型仍需确认。")
    if form["localization"] == "required" or (
        form["localization"] == "unknown" and form["sensitive"] != "no"
    ):
        compliance.append("需核对目标地区的数据本地化要求与落地安排。")
    if form["localization"] == "reviewed" and (
        not form["explicit_destinations"] or not form["data_notes"]
    ):
        compliance.append("请记录已核对的适用范围，并勾选经确认的落地地区。")

    ip = form["ip"]
    ip_label = IP_OPTIONS[ip]
    issues = []
    followups = []
    if band is None:
        issues.append("100 Mbps 及以上按项目人工询价")
    if "other" in cases:
        issues.append("非标准场景需售前核算")
    if form["layout"] != "alternatives" or (len(form["markets"]) > 1 and not form["explicit_destinations"]):
        issues.append("跨区组网需核对各落地的接入点、负载和 IP 分配")
    if form["sites"] > 1 and form["site_profile"] != "similar":
        issues.append("请确认各接入点的独立带宽和资费")
    if form["purpose"] in ("private", "both") or "branch" in cases:
        issues.append("私网互联需按站点及拓扑单独核算")
    if form["redundancy"] == "backup":
        issues.append("备用线路与切换方案需单独核算")
    if form["transfer_gb"] and not form["upload_window"]:
        followups.append("已记录上传量，请补充集中上传需要完成的时间。")
        if not (form["observed"] or form["baseline"]):
            issues.append("上传时限和实测带宽峰值均未确认，需补测带宽")
    if form["streams"] and form["video_quality"] == "unknown":
        followups.append("推流画质待确认，暂按全高清估算。")
    if not form["platforms"]:
        followups.append("请补充实际访问的平台、系统或服务器所在地。")
    if not form["target_countries"] and not form["explicit_destinations"]:
        followups.append("请确认实际业务国家及可用落地节点。")
    if form["symptoms"]:
        followups.append("已记录现网问题，请核对运营商链路监测、现有出口与平台反馈。")
    if form["latency"]:
        followups.append(f"请实测各站到落地节点的 RTT，并核对 {form['latency']} ms 时延目标。")
    if ip == "native" and form["ip_evidence"] == "pending":
        issues.append("原生住宅 IP 要求待核实")
    if ip in ("standard", "unsure") and (form["fixed"] == "yes" or form["dedicated"] == "yes"):
        ip_label = "固定或独享出口待确认"
        issues.append("请核对固定、独享出口的资源和单价")
    if ip == "static":
        issues.append("固定公网 IP 资源及价格待确认")
    if ip == "unsure":
        issues.append("出口 IP 要求及可能的附加费用待确认")
    if form["latency"]:
        issues.append("需实测验证时延目标")
    if ip == "native":
        followups.append("请由运营商核实住宅属性、归属地及固定或独享要求。")

    options = []
    if not compliance:
        for region in form["destinations"]:
            rate = rates.get(region)
            line_rate = None
            if rate and band:
                line_rate = rate["bands"].get(band[0]) if rate.get("bands") else rate["bandwidth"]
            line_total = line_rate * bandwidth * form["sites"] if line_rate is not None else None
            native_rate = rate["native_ip"] if rate else None
            ip_total = native_rate * form["ip_count"] if ip == "native" and native_rate is not None else None
            regional_issues = issues.copy()
            if not rate:
                regional_issues.append("该地区暂无启用的线路资费")
            if rate and band and line_rate is None:
                regional_issues.append("该地区暂无此带宽区间的线路资费")
            if ip == "native" and native_rate is None:
                regional_issues.append("原生住宅 IP 资源及价格待确认")
            total = line_total + (ip_total or 0) if not regional_issues else None
            options.append(dict(
                region=region, name=REGIONS[region], line_rate=line_rate,
                band=f"{band[0]}–{band[1]} Mbps" if band and rate and rate.get("bands") else None,
                ai=bool(rate and rate.get("ai")),
                native_rate=native_rate, line_total=None if issues else line_total,
                ip_total=None if issues else ip_total, total=total,
                issues=regional_issues, sample=bool(rate and rate["sample"]),
            ))
        if form["layout"] == "alternatives":
            options.sort(key=lambda item: (item["total"] is None, item["sample"], item["total"] or 0))
    return dict(
        bandwidth=None if compliance else bandwidth,
        required=None if compliance else required,
        workload=None if compliance else str(workload.quantize(Decimal("0.01"))),
        ip=ip_label, options=options, compliance=compliance, followups=followups,
        terminal_rate=str(terminal_rate),
    )
