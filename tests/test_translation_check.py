"""Step 697: numbers and glossary terms of a translation compared with its source."""

from __future__ import annotations

import pytest

from vidgen.translation_check import missing_terms, number_difference


@pytest.mark.parametrize(
    ("source", "text", "missing", "added"),
    [
        ("It is right 93 percent of the time.", "Acerta 39 por cento das vezes.", "93", "39"),
        ("In 2019 it had 48 layers.", "En 2091 tenía 48 capas.", "2019", "2091"),
        ("1,500 users", "15.000 Nutzer", "1,500", "15.000"),
        ("1,000 users", "1.000.000 de usuários", "1,000", "1.000.000"),
        ("2,500,000 users", "2 500 utilisateurs", "2,500,000", "2 500"),
        ("It costs $19.99.", "Es kostet 29,99 $.", "19.99", "29,99"),
        ("The error is 9.3%.", "O erro é de 3,9%.", "9.3", "3,9"),
        ("2.5 times faster", "快25倍", "2.5", "25"),
        ("1,500 users", "150 Nutzer", "1,500", "150"),
        ("Python 3.12", "Python 3.21", "3.12", "3.21"),
        ("From 1990 to 1995", "1990年から1959年まで", "1995", "1959"),
        ("It takes 93 milliseconds.", "Isso leva 39 milissegundos.", "93", "39"),
        ("The 21st century, 45 countries", "21세기, 54개국", "45", "54"),
        ("It has 64 heads.", "इसमें ४६ हेड हैं।", "64", "४६"),
        ("At 2:45 pm", "um 14:54 Uhr", "45", "54"),
        # up to twenty
        ("Add 15 grams of coffee.", "Adicione 50 gramas de café.", "15", "50"),
        ("Wait 4 minutes.", "Espere 40 minutos.", "4", "40"),
        ("It has 8 layers.", "Tem 6 camadas.", "8", "6"),
        ("The dose is 0.5 mg.", "Die Dosis beträgt 5 mg.", "0.5", "5"),
        ("Take 2 pills every 8 hours.", "Tome 2 comprimidos a cada 6 horas.", "8", "6"),
        # not the converted value
        ("Water at 93 degrees", "Água a 39 graus", "93", "39"),
        ("At 98.6°F", "Bei 73 °C", "98.6", "73"),
        ("Wait 4 minutes at 90 degrees.", "Espere 40 minutos a 90 graus.", "4", "40"),
        ("60 miles away", "a 10 km", "60", "10"),
        ("It is 10 feet deep.", "Es ist 30 m tief.", "10", "30"),
        ("It weighs 150 pounds.", "Pesa 86 kg.", "150", "86"),
        ("in 2 weeks", "dans 5 semaines", "2", "5"),
    ],
)
def test_other_numbers(source: str, text: str, missing: str, added: str) -> None:
    assert number_difference(source, text) == ([missing], [added])


CORRECT = [
    # percentages, decimals, thousands
    ("It is right 93 percent of the time.", "Acerta 93% das vezes."),
    ("93.5% of 12,500 people", "93,5 % der 12.500 Menschen"),
    ("93.5% of 12,500 people", "93,5 % des 12 500 personnes"),
    ("93.5% of 12,500 people", "93,5 % des 12\u202f500 personnes"),
    ("12,500 people", "12'500 Personen"),
    ("1,234,567.89 in all", "1.234.567,89 no total"),
    ("100,000 people", "1,00,000 लोग"),
    ("64 heads and 2,048 tokens", "६४ हेड और २,०४८ टोकन"),
    ("93% of 2,048", "９３％、２０４８個"),
    ("A chance of .25", "Eine Chance von 0,25"),
    ("ports 100,200 and 300", "端口100、200和300"),
    ("50.0 degrees", "50 graus"),
    # small numbers in words on one side
    ("Mix 2 cups of flour and three eggs.", "Misture duas xícaras de farinha e 3 ovos."),
    ("He scored 2 of the five goals.", "Er schoss zwei der 5 Tore."),
    ("Take 1 tablet twice a day.", "Tome un comprimido 2 veces al día."),
    ("On July 4, 3 ships left.", "7月4日、三隻の船が出港した。"),
    ("A dozen eggs and 6 rolls", "12 Eier und sechs Brötchen"),
    # number words on one side or on both
    ("100 users, ninety percent of them in Brazil", "Cem usuários, 90% deles no Brasil"),
    ("100 users, and half of them pay", "cent utilisateurs, et 50 % d'entre eux paient"),
    ("In nineteen ninety-three, 50 people", "1993 waren es fünfzig Leute"),
    ("One hundred and five of 200", "105 de duzentos"),
    ("25 thousand users", "25.000 usuários"),
    ("1.5 million users in 2019", "2019年有150万用户"),
    ("25,000 users", "2万5000人のユーザー"),
    ("25,000 users", "사용자 2만 5천 명"),
    ("1,500,000 users", "15 लाख उपयोगकर्ता"),
    ("$3 billion", "3.000 millones de dólares"),
    ("250K views", "250 mil visualizações"),
    ("35,000 people", "35 bin kişi"),
    ("The 10 largest cost $45B.", "Die 10 größten kosten 45 Milliarden Dollar."),
    ("25% off", "打75折"),
    ("3 out of 4 users", "75% dos usuários"),
    # dates and years
    ("March 25, 2024", "25 de março de 2024"),
    ("March 25, 2024", "am 25.3.2024"),
    ("March 25, 2024", "2024年3月25日"),
    ("on December 24", "am 24.12. um acht"),
    ("12/31/2024", "31.12.2024"),
    ("2024-03-25", "25/03/2024"),
    ("The 1990s", "Die 90er Jahre"),
    ("The '80s", "Los años 1980"),
    ("From 1990-95", "De 1990 a 1995"),
    ("The mid-1800s", "Mitte des 19. Jahrhunderts"),
    ("In 1985, 40 people", "昭和60年、40人"),
    ("In 2024", "ในปี พ.ศ. 2567"),
    # times
    ("at 3:30 pm", "às 15h30"),
    ("at 9:45 pm", "um 21.45 Uhr"),
    ("at 9.10pm", "um 21.10 Uhr"),
    ("at 9 pm", "à 21 h"),
    ("at 8:30", "um halb 9"),
    ("for 90 minutes", "pendant 1 h 30"),
    ("for 1.5 hours", "90分間"),
    ("22.5 hours", "22 horas e meia"),
    ("2.5 hours", "2時間半"),
    ("in 2 weeks", "in 14 Tagen"),
    ("in 2 weeks", "dans 15 jours"),
    # prices and units
    ("It costs $19.99.", "Custa US$ 19,99."),
    ("€3.50", "3 € 50"),
    ("Bake at 350 degrees.", "Bei 180 Grad backen."),
    ("3.6 degrees warmer", "2 Grad wärmer"),
    ("5 miles", "8 km"),
    ("1 cup of flour", "120 g Mehl"),
    ("200 ml", "20cl"),
    ("for 3 months", "por 90 dias"),
    ("2 decades", "20 Jahre"),
    ("6 feet 2 inches tall", "1,88 m groß"),
    ("on the 3rd floor", "im 2. Stock"),
    ("Blood pressure of 120/80", "Pressão de 12 por 8"),
    ("The 19th century", "1800-talet"),
    ("60 miles away", "a 100 km"),
    ("At 98.6°F", "Bei 37 °C"),
    ("It weighs 150 pounds.", "体重は68キロです。"),
    ("a 6-foot-2 player at 65 mph", "ein 1,88 m großer Spieler mit 105 km/h"),
    ("30 km/h", "30 किमी/घंटा"),
    ("He is 5'11\" tall.", "Er ist 180 cm groß."),
    ("1.75 m", "175センチ"),
    ("in 0.05 seconds", "em 50 ms"),
    ("a probability of 0.93", "uma probabilidade de 93%"),
    ("on 3.5 and on 40 pages", "3,5 / 40"),
    # ordinals, scores, ranges, versions, names
    ("The 21st of 32 teams", "O 21º de 32 times"),
    ("The 42nd street", "第42街"),
    ("They won 3-2 after 120 minutes.", "Sie gewannen 3:2 nach 120 Minuten."),
    ("They won 102 to 98.", "102대 98로 이겼다."),
    ("20-30 people", "20 à 30 personnes"),
    ("Version 3.10.4 of Python", "Python-Version 3.10.4"),
    ("GPT-4 and H.264 at 1080p, 24 fps", "GPT-4 e H.264 em 1080p, 24 qps"),
    ("Louis XIV reigned 72 years.", "Louis XIV régna 72 ans."),
    # one side only: a number left out is not reported
    ("See the 45 pictures on page 12.", "Veja as imagens."),
    ("No number", "नहीं 45"),
]


@pytest.mark.parametrize(("source", "text"), [*CORRECT, *((text, source) for source, text in CORRECT)])
def test_a_correct_translation_is_silent(source: str, text: str) -> None:
    assert number_difference(source, text) is None


def test_small_numbers_need_a_language_whose_number_words_are_known() -> None:
    assert number_difference("3 der fünf Teams", "trois des 5 équipes", "de", "fr") is None
    assert number_difference("3 der fünf Teams", "três dos 5 times", "de", "pt") is None
    assert number_difference("Es hat 8 Schichten.", "Tem 6 camadas.", "de", "pt") == (["8"], ["6"])


GLOSSARY = {
    "learning rate": "taxa de aprendizado", "learning": "aprendizagem", "PyTorch": "PyTorch", "network": ["rede", "malha"],
    "loss function": "função de perda", "GPU": "GPU", "AI": "IA",
}


@pytest.mark.parametrize(
    ("source", "text", "missing"),
    [
        ("The learning rate is small.", "A taxa de aprendizagem é pequena.", ["learning rate"]),
        ("The learning rate is small.", "A taxa de aprendizado é pequena.", []),
        ("Learning rates fall.", "As Taxas iniciais do aprendizado caem.", []),
        ("Loss functions in PyTorch", "Funções de perda no Pytorch", []),
        ("Loss functions in PyTorch", "Funções de custo no TensorFlow", ["loss function", "PyTorch"]),
        ("A network on GPUs", "Uma malha em GPUs", []),
        ("A network of networks", "Um modelo de modelos", ["network"]),
        ("AI is here.", "A inteligência artificial chegou: tecnologia.", ["AI"]),
        ("Nothing of the list, not even networking", "Nada da lista", []),
    ],
)
def test_glossary_terms(source: str, text: str, missing: list[str]) -> None:
    assert [term for term, _ in missing_terms(source, text, GLOSSARY)] == missing


@pytest.mark.parametrize(
    ("form", "text"),
    [
        ("Modell", "Große Sprachmodelle lernen."),
        ("neuronales Netz", "in neuronalen Netzen"),
        ("Satz", "Die Sätze sind kurz."),
        ("réseau de neurones", "Les réseaux de neurones"),
        ("taux d'apprentissage", "le taux d’apprentissage"),
        ("retro-propagação", "a retropropagação"),
        ("función de pérdida", "las funciones de pérdida"),
        ("нейронная сеть", "в нейронной сети"),
        ("学習率", "この学習率は小さい"),
        ("モデル", "大規模モデルが"),
        ("神经网络", "一个神经网络"),
        ("신경망", "신경망은 배운다"),
        ("학습률", "작은 학습 률을"),
        ("मॉडल", "बड़े मॉडलों में"),
        ("GPU", "使用GPU很快"),
        ("C++", "in C++ geschrieben"),
    ],
)
def test_an_accepted_form_is_found(form: str, text: str) -> None:
    assert missing_terms("a term", text, {"term": form}) == []
    assert missing_terms("a term", "Rien", {"term": form}) == [("term", [form])]


def test_a_term_without_a_translation_yet_asks_for_nothing() -> None:
    assert missing_terms("a term", "Rien", {"term": []}) == []
