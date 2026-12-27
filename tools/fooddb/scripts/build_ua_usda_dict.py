#!/usr/bin/env python3
"""Verify and generate tools/fooddb/config/ua_usda_dictionary.json against downloaded USDA SR Legacy ZIP."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP_PATH = ROOT / "data" / "raw" / "usda" / "FoodData_Central_sr_legacy_food_json.zip"
OUT_PATH = ROOT / "config" / "ua_usda_dictionary.json"

# (slug, name_uk, state, category_uk, aliases, exact_or_preferred_usda_desc)
TARGETS: list[tuple[str, str, str, str, list[str], str]] = [
    ("buckwheat-raw", "Гречка (крупа гречана суха)", "raw", "Крупи та злаки", ["гречка", "гречана крупа", "ядриця"], "Buckwheat groats, roasted, dry"),
    ("buckwheat-cooked", "Гречка варена (гречана каша)", "boiled", "Крупи та злаки", ["гречана каша", "гречка варена"], "Buckwheat groats, roasted, cooked"),
    ("millet-raw", "Пшоно (крупа пшоняна суха)", "raw", "Крупи та злаки", ["пшоно", "пшоняна крупа"], "Millet, raw"),
    ("millet-cooked", "Пшоняна каша варена", "boiled", "Крупи та злаки", ["пшоняна каша", "пшоно варене"], "Millet, cooked"),
    ("oats-raw", "Вівсяні пластівці (сухі)", "raw", "Крупи та злаки", ["вівсянка", "геркулес", "вівсяні пластівці"], "Cereals, oats, regular and quick, not fortified, dry"),
    ("oatmeal-cooked", "Вівсяна каша на воді", "boiled", "Крупи та злаки", ["вівсянка варена", "вівсяна каша"], "Cereals, oats, regular and quick, unenriched, cooked with water (includes boiling and microwaving), without salt"),
    ("rice-white-raw", "Рис білий (сухий)", "raw", "Крупи та злаки", ["рис", "рисова крупа"], "Rice, white, long-grain, regular, raw, unenriched"),
    ("rice-white-cooked", "Рис білий варений", "boiled", "Крупи та злаки", ["рис варений", "рисова каша"], "Rice, white, long-grain, regular, unenriched, cooked without salt"),
    ("barley-raw", "Перлова крупа (суха)", "raw", "Крупи та злаки", ["перловка", "перлова крупа"], "Barley, pearled, raw"),
    ("barley-cooked", "Перлова каша варена", "boiled", "Крупи та злаки", ["перловка варена", "перлова каша"], "Barley, pearled, cooked"),
    ("cornmeal-yellow", "Кукурудзяна крупа (борошно)", "raw", "Крупи та злаки", ["кукурудзяна крупа", "полента"], "Cornmeal, degermed, unenriched, yellow"),
    ("semolina-raw", "Манна крупа (манка)", "raw", "Крупи та злаки", ["манка", "манна крупа"], "Semolina, unenriched"),
    ("wheat-flour", "Борошно пшеничне", "raw", "Борошно та випічка", ["борошно", "мука пшенична"], "Wheat flour, white, all-purpose, unenriched"),
    ("rye-bread", "Хліб житній", "ready", "Хліб та випічка", ["житній хліб", "чорний хліб"], "Bread, rye"),
    ("white-bread", "Хліб пшеничний (батон)", "ready", "Хліб та випічка", ["білий хліб", "батон"], "Bread, white, commercially prepared"),
    ("chicken-breast-raw", "Куряче філе (сире)", "raw", "М'ясо та птиця", ["куряча грудка", "філе курки", "м'ясо курки"], "Chicken, broilers or fryers, breast, meat only, raw"),
    ("chicken-breast-baked", "Куряче філе запечене", "baked", "М'ясо та птиця", ["куряча грудка запечена", "філе куряче печене"], "Chicken, broilers or fryers, breast, meat only, cooked, roasted"),
    ("chicken-breast-boiled", "Куряче філе варене", "boiled", "М'ясо та птиця", ["куряча грудка варена"], "Chicken, broilers or fryers, breast, meat only, cooked, stewed"),
    ("turkey-breast-raw", "Філе індички (сире)", "raw", "М'ясо та птиця", ["індичка", "індиче філе", "м'ясо індички"], "Turkey, whole, breast, meat only, raw"),
    ("pork-loin-raw", "Свинина (вирізка / пісне м'ясо, сира)", "raw", "М'ясо та птиця", ["свинина", "м'ясо свинини"], "Pork, fresh, loin, tenderloin, separable lean only, raw"),
    ("pork-shoulder-raw", "Свинина (лопатка / м'ясо, сира)", "raw", "М'ясо та птиця", ["свинина лопатка", "м'ясо свинина"], "Pork, fresh, shoulder, whole, separable lean and fat, raw"),
    ("pork-fatback", "Сало свиняче (сире)", "raw", "М'ясо та птиця", ["сало", "шпик"], "Pork, fresh, variety meats and by-products, fat, raw"),
    ("beef-lean-raw", "Яловичина пісна (сира)", "raw", "М'ясо та птиця", ["яловичина", "м'ясо яловичини", "говядина"], "Beef, chuck, arm pot roast, separable lean only, trimmed to 0\" fat, all grades, raw"),
    ("beef-ground-raw", "Фарш яловичий (15% жиру, сирий)", "raw", "М'ясо та птиця", ["фарш", "яловичий фарш", "м'ясо"], "Beef, ground, 85% lean meat / 15% fat, raw"),
    ("salmon-raw", "Лосось атлантичний (сирий)", "raw", "Риба та морепродукти", ["лосось", "сьомга", "червона риба"], "Fish, salmon, Atlantic, farmed, raw"),
    ("herring-raw", "Оселедець атлантичний (сирий)", "raw", "Риба та морепродукти", ["оселедець", "риба"], "Fish, herring, Atlantic, raw"),
    ("mackerel-raw", "Скумбрія атлантична (сира)", "raw", "Риба та морепродукти", ["скумбрія", "риба"], "Fish, mackerel, Atlantic, raw"),
    ("cod-raw", "Тріска / біла риба (сира)", "raw", "Риба та морепродукти", ["тріска", "хек", "біла риба"], "Fish, cod, Atlantic, raw"),
    ("egg-raw", "Яйце куряче (сире)", "raw", "Яйця", ["яйце", "яйця", "курячі яйця"], "Egg, whole, raw, fresh"),
    ("egg-boiled", "Яйце куряче варене", "boiled", "Яйця", ["варене яйце", "яйця варені", "варені яйця"], "Egg, whole, cooked, hard-boiled"),
    ("egg-fried", "Яєчня смажена (яйце смажене)", "fried", "Яйця", ["яєчня", "смажене яйце"], "Egg, whole, cooked, fried"),
    ("milk-2-0", "Молоко коров'яче 2%", "ready", "Молочні продукти", ["молоко", "молоко 2%"], "Milk, reduced fat, fluid, 2% milkfat, with added vitamin A and vitamin D"),
    ("milk-3-25", "Молоко коров'яче 3.25%", "ready", "Молочні продукти", ["молоко цільне", "молоко 3.2%"], "Milk, whole, 3.25% milkfat, with added vitamin D"),
    ("kefir-lowfat", "Кефір нежирний", "ready", "Молочні продукти", ["кефір", "кефир"], "Kefir, plain, lowfat"),
    ("yogurt-plain", "Йогурт натуральний без цукру", "ready", "Молочні продукти", ["йогурт", "натуральний йогурт"], "Yogurt, plain, whole milk"),
    ("sour-cream", "Сметана 20%", "ready", "Молочні продукти", ["сметана", "сметана 20%"], "Cream, sour, cultured"),
    ("cottage-cheese-2", "Сир кисломолочний 2%", "ready", "Молочні продукти", ["творог", "творог 2%", "домашній сир", "сир кисломолочний"], "Cheese, cottage, lowfat, 2% milkfat"),
    ("cottage-cheese-5", "Сир кисломолочний класичний (4–5%)", "ready", "Молочні продукти", ["творог", "творог 5%", "домашній сир", "сир кисломолочний"], "Cheese, cottage, creamed, large or small curd"),
    ("hard-cheese-gouda", "Сир твердий (Гауда)", "ready", "Молочні продукти", ["твердий сир", "сир гауда"], "Cheese, gouda"),
    ("bryndza-feta", "Бринза / сир Фета", "ready", "Молочні продукти", ["бринза", "фета", "сир бринза"], "Cheese, feta"),
    ("butter-unsalted", "Масло вершкове 82%", "ready", "Молочні продукти", ["вершкове масло", "масло 82%", "солодковершкове масло"], "Butter, without salt"),
    ("sunflower-oil", "Олія соняшникова", "ready", "Олії та жири", ["олія", "соняшникова олія", "рослинна олія"], "Oil, sunflower, linoleic, (approx. 65%)"),
    ("olive-oil", "Олія оливкова", "ready", "Олії та жири", ["оливкова олія"], "Oil, olive, salad or cooking"),
    ("beet-raw", "Буряк червоний (сирий)", "raw", "Овочі", ["буряк", "свекла"], "Beets, raw"),
    ("beet-boiled", "Буряк варений", "boiled", "Овочі", ["буряк варений", "варений буряк", "свекла варена"], "Beets, cooked, boiled, drained"),
    ("potato-raw", "Картопля (сира)", "raw", "Овочі", ["картопля", "картошка", "бараболя"], "Potatoes, flesh and skin, raw"),
    ("potato-boiled", "Картопля варена", "boiled", "Овочі", ["варена картопля", "картопля відварна"], "Potatoes, boiled, cooked without skin, flesh, without salt"),
    ("cabbage-raw", "Капуста білокачанна (сира)", "raw", "Овочі", ["капуста", "свіжа капуста"], "Cabbage, raw"),
    ("sauerkraut", "Капуста квашена", "fermented", "Овочі", ["квашена капуста", "кисла капуста"], "Sauerkraut, canned, solids and liquids"),
    ("carrot-raw", "Морква (сира)", "raw", "Овочі", ["морква", "морковка"], "Carrots, raw"),
    ("carrot-boiled", "Морква варена", "boiled", "Овочі", ["варена морква"], "Carrots, cooked, boiled, drained, without salt"),
    ("onion-raw", "Цибуля ріпчаста (сира)", "raw", "Овочі", ["цибуля", "лук"], "Onions, raw"),
    ("garlic-raw", "Часник (свіжий)", "raw", "Овочі", ["часник", "чеснок"], "Garlic, raw"),
    ("tomato-raw", "Помідор (томат свіжий)", "raw", "Овочі", ["помідор", "томат", "помідори"], "Tomatoes, red, ripe, raw, year round average"),
    ("tomato-paste", "Томатна паста (без солі)", "canned", "Соуси та пасти", ["томатна паста", "томат"], "Tomato products, canned, paste, without salt added"),
    ("cucumber-raw", "Огірок свіжий", "raw", "Овочі", ["огірок", "огірки"], "Cucumber, with peel, raw"),
    ("pickled-cucumber", "Огірок солоний / квашений", "fermented", "Овочі", ["солоний огірок", "квашений огірок", "маринований огірок"], "Pickles, cucumber, sour"),
    ("bell-pepper-raw", "Перець солодкий червоний", "raw", "Овочі", ["болгарський перець", "солодкий перець"], "Peppers, sweet, red, raw"),
    ("sorrel-greens", "Щавель / зелень шпинатна (сирий)", "raw", "Овочі та зелень", ["щавель", "шпинат", "зелень"], "Spinach, raw"),
    ("mushrooms-raw", "Печериці свіжі (гриби)", "raw", "Гриби", ["гриби", "печериці", "шампіньйони"], "Mushrooms, white, raw"),
    ("peas-dry", "Горох колотий (сухий)", "raw", "Бобові", ["горох", "сухий горох"], "Peas, split, mature seeds, raw"),
    ("beans-dry", "Квасоля (суха)", "raw", "Бобові", ["квасоля", "фасоль"], "Beans, kidney, all types, mature seeds, raw"),
    ("beans-boiled", "Квасоля варена", "boiled", "Бобові", ["варена квасоля", "квасоля відварна"], "Beans, kidney, all types, mature seeds, cooked, boiled, without salt"),
    ("lentils-raw", "Сочевиця (суха)", "raw", "Бобові", ["сочевиця", "чечевиця"], "Lentils, raw"),
    ("lentils-boiled", "Сочевиця варена", "boiled", "Бобові", ["варена сочевиця"], "Lentils, mature seeds, cooked, boiled, without salt"),
    ("apple-raw", "Яблуко свіже", "raw", "Фрукти та ягоди", ["яблуко", "яблука"], "Apples, raw, with skin"),
    ("apple-dried", "Яблука сушені (сухофрукти)", "dried", "Сухофрукти", ["сушені яблука", "сушка яблука"], "Apples, dried, sulfured, uncooked"),
    ("pear-dried", "Груші сушені (сухофрукти)", "dried", "Сухофрукти", ["сушені груші", "сушка груші"], "Pears, dried, sulfured, uncooked"),
    ("prunes-dried", "Чорнослив (слива сушена)", "dried", "Сухофрукти", ["чорнослив", "сушені сливи"], "Plums, dried (prunes), uncooked"),
    ("raisins", "Родзинки (ізюм)", "dried", "Сухофрукти", ["родзинки", "ізюм"], "Raisins, seedless"),
    ("sour-cherry", "Вишня свіжа / заморожена", "raw", "Фрукти та ягоди", ["вишня", "вишні"], "Cherries, sour, red, raw"),
    ("banana-raw", "Банан свіжий", "raw", "Фрукти та ягоди", ["банан", "банани"], "Bananas, raw"),
    ("strawberry-raw", "Полуниця свіжа", "raw", "Фрукти та ягоди", ["полуниця", "клубніка"], "Strawberries, raw"),
    ("walnut", "Горіх волоський", "raw", "Горіхи та насіння", ["волоський горіх", "грецький горіх"], "Nuts, walnuts, english"),
    ("almond", "Мигдаль", "raw", "Горіхи та насіння", ["мигдаль", "мигдальний горіх"], "Nuts, almonds"),
    ("sunflower-seeds", "Насіння соняшнику (очищене)", "dried", "Горіхи та насіння", ["насіння соняшнику", "соняшникове насіння"], "Seeds, sunflower seed kernels, dried"),
    ("pumpkin-seeds", "Насіння гарбуза (очищене)", "dried", "Горіхи та насіння", ["насіння гарбуза", "гарбузове насіння"], "Seeds, pumpkin and squash seed kernels, dried"),
    ("sugar-white", "Цукор білий", "ready", "Солодощі та приправи", ["цукор", "сахар"], "Sugars, granulated"),
    ("honey", "Мед бджолиний", "ready", "Солодощі та приправи", ["мед", "натуральний мед"], "Honey"),
    ("starch", "Крохмаль харчовий", "ready", "Борошно та випічка", ["крохмаль", "картопляний крохмаль", "кукурудзяний крохмаль"], "Cornstarch"),
    ("yeast-dry", "Дріжджі сухі хлібопекарські", "dried", "Борошно та випічка", ["дріжджі"], "Leavening agents, yeast, baker's, active dry"),
    ("salt-table", "Сіль кухонна", "ready", "Солодощі та приправи", ["сіль"], "Salt, table"),
    ("water-drinking", "Вода питна", "ready", "Напої", ["вода", "питна вода"], "Water, tap, drinking"),
    ("coffee-brewed", "Кава заварена чорна", "ready", "Напої", ["кава", "чорна кава", "американо", "еспресо"], "Beverages, coffee, brewed, prepared with tap water"),
    ("tea-black", "Чай чорний заварений", "ready", "Напої", ["чай", "чорний чай"], "Beverages, tea, black, brewed, prepared with tap water"),
]


def main() -> None:
    zf = zipfile.ZipFile(ZIP_PATH)
    jn = [n for n in zf.namelist() if n.endswith(".json")][0]
    foods = list(json.load(zf.open(jn)).values())[0]
    by_desc = {f["description"].lower(): f for f in foods}

    entries = []
    missing = []
    for slug, name_uk, state, cat_uk, aliases, target_desc in TARGETS:
        f = by_desc.get(target_desc.lower())
        if f is None:
            # Strict fallback: require all significant words
            words = [w.strip(",()\"") for w in target_desc.lower().split() if len(w.strip(",()\"")) >= 3]
            best = None
            best_score = -1.0
            for cand in foods:
                d = cand["description"].lower()
                hits = sum(1 for w in words if w in d)
                if hits == len(words):
                    sc = hits - len(d) / 500.0
                    if sc > best_score:
                        best_score = sc
                        best = cand
            f = best
        if f is None:
            missing.append((slug, target_desc))
            continue
        entries.append(
            {
                "slug": slug,
                "fdc_id": f["fdcId"],
                "en_match": f["description"],
                "name_uk": name_uk,
                "state": state,
                "category_uk": cat_uk,
                "aliases": aliases,
            }
        )

    OUT_PATH.write_text(
        json.dumps(
            {
                "description": "Verified Ukrainian dictionary mapped to exact USDA FoodData Central SR Legacy fdcIds (CC0 1.0)",
                "count": len(entries),
                "entries": entries,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Matched: {len(entries)} / {len(TARGETS)}, Missing: {len(missing)}")
    for slug, td in missing:
        print(f"  MISSING: {slug} -> {td}")


if __name__ == "__main__":
    main()
