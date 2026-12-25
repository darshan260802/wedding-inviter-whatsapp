"""Write English spellings of Gujarati names in Gujarati script."""

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

# The model often misspells these, so a known spelling always comes first.
WORDS = """
and અને family પરિવાર parivar પરિવાર mr શ્રી shri શ્રી shree શ્રી mrs શ્રીમતી
smt શ્રીમતી shrimati શ્રીમતી ms સુશ્રી miss કુમારી dr ડૉ. bhai ભાઈ ben બેન ji જી
uncle અંકલ aunty આંટી auntie આંટી kaka કાકા kaki કાકી mama મામા mami મામી
masi માસી masa માસા foi ફોઈ fua ફુઆ dada દાદા dadi દાદી nana નાના nani નાની
a એ b બી c સી d ડી e ઈ f એફ g જી h એચ i આઈ j જે k કે l એલ m એમ n એન o ઓ p પી
q ક્યૂ r આર s એસ t ટી u યુ v વી w ડબ્લ્યુ x એક્સ y વાય z ઝેડ
agrawal અગ્રવાલ agarwal અગ્રવાલ ahir આહીર amin અમીન bhagat ભગત bhatt ભટ્ટ
bhavsar ભાવસાર barot બારોટ bharwad ભરવાડ brahmbhatt બ્રહ્મભટ્ટ chaudhary ચૌધરી
chaudhari ચૌધરી choudhary ચૌધરી chauhan ચૌહાણ chavda ચાવડા chokshi ચોકસી
dabhi ડાભી darji દરજી dave દવે desai દેસાઈ dholakia ધોળકિયા dodiya ડોડિયા
doshi દોશી gajjar ગજ્જર gandhi ગાંધી ghelani ઘેલાણી gohil ગોહિલ gor ગોર
goswami ગોસ્વામી hirpara હીરપરા jadeja જાડેજા jain જૈન jani જાની jhala ઝાલા
jhaveri ઝવેરી zaveri ઝવેરી joshi જોશી kachhadiya કાછડિયા kakadiya કાકડિયા
kansara કંસારા kapadia કાપડિયા kapadiya કાપડિયા khatri ખત્રી kotak કોટક
kothari કોઠારી lakhani લાખાણી limbachiya લિંબાચિયા makwana મકવાણા
mehta મહેતા mistry મિસ્ત્રી mistri મિસ્ત્રી modi મોદી nayak નાયક oza ઓઝા ojha ઓઝા
panchal પંચાલ pandya પંડ્યા parekh પારેખ parikh પરીખ parmar પરમાર patel પટેલ
pathak પાઠક prajapati પ્રજાપતિ purohit પુરોહિત raichura રાયચુરા rana રાણા
rathod રાઠોડ rathore રાઠોડ raval રાવલ rawal રાવલ sanghvi સંઘવી sanghavi સંઘવી
savaliya સાવલિયા savalia સાવલિયા shah શાહ sheth શેઠ shukla શુક્લ solanki સોલંકી
soni સોની suthar સુથાર tank ટાંક thakkar ઠક્કર thakor ઠાકોર thaker ઠાકર
trivedi ત્રિવેદી upadhyay ઉપાધ્યાય vaghela વાઘેલા vaghasiya વઘાસિયા
vyas વ્યાસ zala ઝાલા
mansi માનસી manasi માનસી khushbu ખુશ્બુ jignesh જીગ્નેશ surat સુરત
"""
KNOWN = dict(re.findall(r"([a-z]+) (\S+)", WORDS))
ENDINGS = {
    "bhai": "ભાઈ",
    "ben": "બેન",
    "kumar": "કુમાર",
    "sinh": "સિંહ",
}
CASES = ["એ", "ની", "નો", "ના", "નું", "ને", "માં", "થી"]
LONGEST = 40


@lru_cache(1)
def model():
    import ctranslate2

    return ctranslate2.Translator(
        str(Path(__file__).parent / "models" / "gujarati"),
        compute_type="int8",
        intra_threads=2,
    )


def guess(words):
    """The model's spellings for lowercase words, most likely first."""
    results = model().translate_batch(
        [["__gu__", *word] for word in words],
        beam_size=5,
        num_hypotheses=5,
        max_batch_size=64,
        max_decoding_length=80,
    )
    for word, result in zip(words, results, strict=True):
        found = ["".join(h) for h in result.hypotheses]
        # Drop other scripts, and forms with a case ending such as પટેલની.
        yield (
            word,
            [
                w
                for w in dict.fromkeys(found)
                if re.fullmatch("[\u0a80-\u0aff]+", w)
                and not any(w == x + e for x in found for e in CASES)
            ],
        )


def stem(word):
    for ending, script in ENDINGS.items():
        if word not in KNOWN and word.endswith(ending) and len(word) > len(ending) + 2:
            return word.removesuffix(ending), script
    return None, ""


def fixed(word):
    return len(word) == 1 or KNOWN.get(word, "").endswith(".")


def spellings(word, guesses):
    """Every offered spelling, and whether the first one is known to be right."""
    known = KNOWN.get(word)
    if fixed(word):
        return [known], True
    options = [known] if known else []
    base, script = stem(word)
    if base:
        options += [w + script for w in spellings(base, guesses)[0]]
    return list(dict.fromkeys(options + guesses[word]))[:6], bool(known)


def split(name):
    # Accents would hide a letter from the model. Gujarati text stays intact.
    name = re.sub(
        "[\u00c0-\u024f]",
        lambda m: re.sub("[^A-Za-z]", "", unicodedata.normalize("NFKD", m[0])) or m[0],
        name,
    )
    name = re.sub(r"\b(mrs?|ms|smt|shri|shree|dr)\.", r"\1", name, flags=re.IGNORECASE)
    return re.findall("[A-Za-z]+|&|[^A-Za-z&]+", name)


def spell(names):
    """Split names into words with spellings, and separators without any."""
    split_names = [split(name) for name in names]
    words = {
        text: "and" if text == "&" else text.lower()
        for texts in split_names
        for text in texts
        if re.fullmatch("[A-Za-z]+|&", text) and len(text) <= LONGEST
    }
    ask = {w for w in words.values() if not fixed(w)}
    ask |= {base for w in ask if (base := stem(w)[0])}
    guesses = dict(guess(sorted(ask))) if ask else {}
    found = {text: spellings(word, guesses) for text, word in words.items()}
    return [
        [
            {
                "text": text,
                "options": found[text][0] if text in found else [],
                "sure": found[text][1]
                if text in found
                else not re.search("[A-Za-z]", text),
            }
            for text in texts
        ]
        for texts in split_names
    ]
