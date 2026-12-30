"""Winter-event merchant catalog and Telegram presentation helpers."""
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from inventory import ITEMS, rarity_text

WINTER_MERCHANT_ITEMS = (
    {
        "id": "winter_sabre",
        "price": 12,
        "description": "Клинок ледяного дозора. Усиленный удар и небольшой шанс критического попадания.",
    },
    {
        "id": "winter_guard_armor",
        "price": 12,
        "description": "Панцирь хранителей святилища, закалённый в вечной метели.",
    },
    {
        "id": "blizzard_ring",
        "price": 8,
        "description": "Перстень, в котором заключён холод северной бури.",
    },
    {
        "id": "health_potion",
        "price": 2,
        "description": "Обычное лечебное зелье. Можно покупать несколько раз.",
    },
)
WINTER_MERCHANT_BY_ID = {entry["id"]: entry for entry in WINTER_MERCHANT_ITEMS}


def serialize_winter_merchant(inventory):
    counts = {}
    for item_id in inventory:
        counts[item_id] = counts.get(item_id, 0) + 1
    items = []
    for entry in WINTER_MERCHANT_ITEMS:
        item = ITEMS[entry["id"]]
        items.append({
            **entry,
            "name": item["name"],
            "type": item["type"],
            "rarity": item.get("rarity", "common"),
            "rarity_label": item.get("rarity_label", "ОБЫЧНЫЙ"),
            "damage": item.get("damage"),
            "armor": item.get("armor"),
            "heal": item.get("heal"),
            "crit_chance": item.get("crit_chance", 0),
            "dodge_chance": item.get("dodge_chance", 0),
            "owned": counts.get(entry["id"], 0),
        })
    return {
        "shards": counts.get("snowflake_shard", 0),
        "items": items,
        "closing": "15 января 2027",
    }


def winter_merchant_text(inventory):
    catalog = serialize_winter_merchant(inventory)
    lines = [
        "❄️ ЗИМНИЙ ТОРГОВЕЦ",
        "",
        "У старого маяка появился хранитель припасов. Он принимает только снежные осколки.",
        f"Твой запас: ❄️ {catalog['shards']} снежных осколков.",
        "",
    ]
    for item in catalog["items"]:
        data = ITEMS[item["id"]]
        stats = []
        if data.get("damage"):
            stats.append(f"урон +{data['damage']}")
        if data.get("armor"):
            stats.append(f"защита +{data['armor']}")
        if data.get("crit_chance"):
            stats.append(f"крит +{int(data['crit_chance'] * 100)}%")
        if data.get("heal"):
            stats.append(f"лечение {data['heal']} HP")
        detail = " · ".join(stats)
        status = " · уже есть" if item["owned"] and item["id"] != "health_potion" else ""
        lines.append(
            f"{data['name']} — ❄️ {item['price']} осколков"
            + (f"\n{rarity_text(data)}" if data.get("rarity") else "")
            + (f"\n{detail}" if detail else "")
            + f"\n{item['description']}{status}"
        )
        lines.append("")
    lines.append("Обмен доступен до 15 января включительно. Неизрасходованные осколки останутся у тебя.")
    return "\n".join(lines)


def winter_merchant_keyboard(inventory):
    catalog = serialize_winter_merchant(inventory)
    rows = []
    for item in catalog["items"]:
        if item["owned"] and item["id"] != "health_potion":
            continue
        if catalog["shards"] < item["price"]:
            continue
        rows.append([InlineKeyboardButton(
            text=f"❄️ Купить {ITEMS[item['id']]['name']} · {item['price']}",
            callback_data=f"world:winter_buy:{item['id']}",
        )])
    rows.append([InlineKeyboardButton(
        text="↩️ Вернуться к святилищу",
        callback_data="world:here:0:-2",
    )])
    return InlineKeyboardMarkup(inline_keyboard=rows)
