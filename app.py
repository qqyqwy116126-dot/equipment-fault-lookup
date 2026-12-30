"""设备故障速查表：根据故障现象查询常见原因和排查步骤。"""

import argparse
import json
import sys
import unicodedata
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent / "faults.json"
TEXT_FIELDS = ("类别", "故障现象")
LIST_FIELDS = ("关键词", "可能原因", "排查步骤")
DISCLAIMER = "提示：本工具仅供学习参考，实际检修请遵循设备厂家手册和现场安全规定。"


class DataError(Exception):
    """故障数据文件有误。"""


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def is_text_list(value, allow_empty=False):
    return (
        isinstance(value, list)
        and (allow_empty or len(value) > 0)
        and all(is_text(item) for item in value)
    )


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DataError("JSON 中同一个对象出现了重复字段：" + key)
        result[key] = value
    return result


def load_faults(path=DATA_FILE):
    try:
        with open(path, "r", encoding="utf-8-sig") as file:
            data = json.load(file, object_pairs_hook=reject_duplicate_keys)
    except FileNotFoundError:
        raise DataError("找不到故障数据文件：" + str(path))
    except UnicodeDecodeError:
        raise DataError("故障数据文件编码有误，请用 UTF-8 编码保存 faults.json。")
    except json.JSONDecodeError as error:
        raise DataError(
            "faults.json 格式错误：第 {} 行，第 {} 列。请检查引号、逗号和括号。".format(
                error.lineno, error.colno
            )
        )
    except OSError as error:
        raise DataError("无法读取故障数据文件：" + str(error))

    if not isinstance(data, list) or not data:
        raise DataError("faults.json 的最外层必须是非空数组，每个元素是一条故障记录。")

    errors = []
    seen = {}
    for index, entry in enumerate(data, 1):
        prefix = "第 {} 条记录".format(index)
        if not isinstance(entry, dict):
            errors.append(prefix + "必须是一个 JSON 对象。")
            continue
        if is_text(entry.get("故障现象")):
            prefix += "（{}）".format(entry["故障现象"])

        required = TEXT_FIELDS + LIST_FIELDS + ("安全提醒",)
        missing = [field for field in required if field not in entry]
        if missing:
            errors.append(prefix + "缺少字段：" + "、".join(missing) + "。")

        for field in TEXT_FIELDS:
            if field in entry and not is_text(entry[field]):
                errors.append(prefix + "的「{}」必须是非空文字。".format(field))
        for field in LIST_FIELDS:
            if field in entry and not is_text_list(entry[field]):
                errors.append(
                    prefix + "的「{}」必须是非空数组，且每一项都是非空文字。".format(field)
                )
        if "安全提醒" in entry:
            safety = entry["安全提醒"]
            if not (is_text(safety) or is_text_list(safety)):
                errors.append(prefix + "的「安全提醒」必须是非空文字或非空文字数组。")
        if "常用工具" in entry and not is_text_list(entry["常用工具"], allow_empty=True):
            errors.append(prefix + "的「常用工具」必须是文字数组。")

        if is_text(entry.get("故障现象")):
            title = entry["故障现象"].strip()
            if title in seen:
                errors.append(prefix + "的故障现象与第 {} 条重复。".format(seen[title]))
            else:
                seen[title] = index

    if errors:
        raise DataError("故障数据校验失败：" + "\n" + "\n".join("- " + e for e in errors))
    return data


def normalize(text):
    """忽略大小写、全角半角差异、空格和标点。"""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in text if ch.isalnum())


def bigrams(text):
    return {text[i:i + 2] for i in range(len(text) - 1)}


def text_score(query, text):
    if not query or not text:
        return 0
    if query == text:
        return 1000
    if query in text:
        return 800 + int(100 * len(query) / len(text))
    if len(text) >= 2 and text in query:
        return 600 + int(100 * len(text) / len(query))
    return 0


def direct_score(query, entry):
    best = 0
    score = text_score(query, normalize(entry["故障现象"]))
    if score:
        best = score + 20
    for keyword in entry["关键词"]:
        best = max(best, text_score(query, normalize(keyword)))

    category = normalize(entry["类别"])
    parts = [normalize(part) for part in entry["类别"].split("/")]
    if query == category or query in parts:
        best = max(best, 500)
    elif query in category:
        best = max(best, 400)
    return best


def fuzzy_score(query, entry):
    """按共同的连续字词寻找相近故障。"""
    if len(query) < 3:
        return 0
    query_pairs = bigrams(query)
    best = 0
    for original in [entry["故障现象"]] + entry["关键词"]:
        text = normalize(original)
        if len(text) < 2:
            continue
        common = query_pairs & bigrams(text)
        if not common:
            continue
        char_overlap = len(set(query) & set(text)) / len(set(query))
        pair_overlap = len(common) / len(query_pairs)
        if (len(common) >= 2 and char_overlap >= 0.5) or (
            len(common) == 1 and char_overlap >= 0.75
        ):
            score = 100 + int(200 * pair_overlap + 80 * char_overlap)
            best = max(best, min(score, 390))
    return best


def search_faults(faults, query):
    normalized = normalize(query)
    if not normalized:
        return []

    separators = set(",，、;；")
    pieces = [""]
    for ch in query:
        if ch.isspace() or ch in separators:
            pieces.append("")
        else:
            pieces[-1] += ch
    tokens = [normalize(piece) for piece in pieces if normalize(piece)]

    direct = []
    fuzzy = []
    for index, entry in enumerate(faults, 1):
        score = direct_score(normalized, entry)
        if not score and len(tokens) > 1:
            token_scores = [direct_score(token, entry) for token in tokens]
            if all(token_scores):
                score = 450 + int(sum(token_scores) / len(token_scores) / 100)
        if score:
            direct.append((score, index))
        else:
            score = fuzzy_score(normalized, entry)
            if score:
                fuzzy.append((score, index))

    direct.sort(key=lambda item: (-item[0], item[1]))
    fuzzy.sort(key=lambda item: (-item[0], item[1]))
    if direct:
        return [(index, False) for _, index in direct]
    return [(index, True) for _, index in fuzzy[:5]]


def categories(faults):
    result = {}
    for index, entry in enumerate(faults, 1):
        result.setdefault(entry["类别"], []).append(index)
    return result


def show_categories(faults):
    grouped = categories(faults)
    for number, (name, indices) in enumerate(grouped.items(), 1):
        print("{}. {}（{} 条）".format(number, name, len(indices)))
    return list(grouped)


def show_list(faults, indices):
    for index in indices:
        entry = faults[index - 1]
        print("[{}] {}（{}）".format(index, entry["故障现象"], entry["类别"]))


def show_detail(faults, index):
    entry = faults[index - 1]
    print()
    print("===== [{}] {} =====".format(index, entry["故障现象"]))
    print("类别：" + entry["类别"])
    print("关键词：" + "、".join(entry["关键词"]))

    safety = entry["安全提醒"]
    if isinstance(safety, str):
        safety = [safety]
    print("安全提醒：")
    for item in safety:
        print("- " + item)

    print("可能原因（按常见程度排列）：")
    for number, item in enumerate(entry["可能原因"], 1):
        print("{}. {}".format(number, item))

    print("排查步骤：")
    for number, item in enumerate(entry["排查步骤"], 1):
        print("{}. {}".format(number, item))

    if entry.get("常用工具"):
        print("常用工具：" + "、".join(entry["常用工具"]))
    print(DISCLAIMER)


def search_and_show(faults, query):
    results = search_faults(faults, query)
    indices = [index for index, _ in results]
    if not results:
        print("没有找到与「{}」相关的故障。".format(query.strip()))
        print("可以换一个更短的词，例如「电机」「气缸」「漏油」，或按以下类别浏览：")
        show_categories(faults)
        return []

    if results[0][1]:
        print("没有直接对应的结果，以下是与「{}」相近的故障：".format(query.strip()))
    else:
        print("「{}」共找到 {} 条结果（按匹配程度排序）：".format(query.strip(), len(results)))
    show_list(faults, indices)
    return indices


def parse_number(text):
    text = unicodedata.normalize("NFKC", text).strip()
    if text.isascii() and text.isdigit() and len(text) <= 6:
        return int(text)
    return None


def choose_detail(faults, allowed=None):
    while True:
        answer = input("请输入故障编号查看详情（直接回车返回主菜单）：").strip()
        if not answer or answer == "0":
            return
        number = parse_number(answer)
        valid = range(1, len(faults) + 1) if allowed is None else allowed
        if number is not None and number in valid:
            show_detail(faults, number)
            return
        print("编号无效，请输入列表中显示的故障编号。")


def interactive(faults):
    print("欢迎使用设备故障速查表，已加载 {} 条故障记录。".format(len(faults)))
    print(DISCLAIMER)
    while True:
        print()
        print("====== 设备故障速查表 ======")
        print("1. 搜索故障")
        print("2. 按类别浏览")
        print("3. 查看故障详情")
        print("4. 列出全部故障")
        print("0. 退出")
        choice = unicodedata.normalize("NFKC", input("请选择：").strip())

        if choice == "0":
            print("已退出设备故障速查表。")
            return
        if choice == "1":
            query = input("请输入故障现象或关键词（直接回车返回主菜单）：").strip()
            if not query:
                continue
            if not normalize(query):
                print("请输入包含文字或数字的关键词。")
                continue
            indices = search_and_show(faults, query)
            if indices:
                choose_detail(faults, indices)
        elif choice == "2":
            print()
            print("故障类别：")
            names = show_categories(faults)
            while True:
                answer = input("请选择类别编号（直接回车返回主菜单）：").strip()
                if not answer or answer == "0":
                    break
                number = parse_number(answer)
                if number is not None and 1 <= number <= len(names):
                    name = names[number - 1]
                    indices = categories(faults)[name]
                    print()
                    print("【{}】共 {} 条：".format(name, len(indices)))
                    show_list(faults, indices)
                    choose_detail(faults, indices)
                    break
                print("类别编号无效，请重新输入。")
        elif choice == "3":
            print("故障编号范围：1 到 {}，可在主菜单选择 4 查看全部编号。".format(len(faults)))
            choose_detail(faults)
        elif choice == "4":
            print()
            print("全部故障（共 {} 条）：".format(len(faults)))
            show_list(faults, range(1, len(faults) + 1))
            choose_detail(faults)
        else:
            print("无效选项，请输入 0、1、2、3 或 4。")


class ChineseParser(argparse.ArgumentParser):
    def format_help(self):
        return (
            "用法：python app.py [--search 关键词]" + "\n" + "\n"
            + "设备故障速查表。不带参数运行时进入交互菜单。" + "\n" + "\n"
            + "可选参数：" + "\n"
            + "  -h, --help         显示帮助信息" + "\n"
            + "  --search 关键词    搜索故障并退出，同时显示第一条结果的详情" + "\n"
        )

    def format_usage(self):
        return "用法：python app.py [--search 关键词]" + "\n"

    def error(self, message):
        self.exit(
            2,
            self.format_usage()
            + "参数错误。请使用 --search 关键词，或输入 --help 查看帮助。"
            + "\n",
        )


def main(argv=None):
    parser = ChineseParser(add_help=False)
    parser.add_argument("-h", "--help", action="help")
    parser.add_argument("--search", metavar="关键词")
    args = parser.parse_args(argv)

    try:
        faults = load_faults()
    except DataError as error:
        print("错误：" + str(error), file=sys.stderr)
        return 1

    if args.search is not None:
        if not normalize(args.search):
            print("错误：搜索关键词不能为空，请输入文字或数字。", file=sys.stderr)
            return 2
        indices = search_and_show(faults, args.search)
        if indices:
            show_detail(faults, indices[0])
        return 0

    try:
        interactive(faults)
    except (EOFError, KeyboardInterrupt):
        print()
        print("已退出设备故障速查表。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
