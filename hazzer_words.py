"""Curated, single-word Arabic targets; no sensitive topics or external downloads."""
import re
import unicodedata

CATEGORIES = {
    "حيوانات": """
أسد نمر فهد فيل زرافة قرد غزال حصان حمار جمل أرنب سنجاب دب ذئب ثعلب قنفذ
باندا كوالا كنغر تمساح سلحفاة ضفدع أفعى حوت دولفين قرش فقمة أخطبوط بطريق طاووس
""",
    "طيور وكائنات صغيرة": """
نسر صقر عقاب بومة غراب ببغاء حمامة هدهد عصفور بلبل نعامة وزة بطة ديك دجاجة
نحلة فراشة نملة جرادة يعسوب خنفساء عنكبوت بعوضة ذبابة دودة يرقة سمان طنان بجعة نورس
""",
    "ثمار ونباتات": """
تفاح موز برتقال عنب رمان تين خوخ مشمش كمثرى فراولة بطيخ شمام أناناس مانجو ليمون
كيوي كرز توت زيتون نخلة صبار وردة ياسمين نعناع ريحان بقدونس خس جزر خيار طماطم
""",
    "أشياء يومية": """
كرسي طاولة سرير وسادة بطانية مرآة ساعة هاتف قلم دفتر كتاب حقيبة مظلة مفتاح
نافذة باب مصباح شاحن سماعة فرشاة ملعقة شوكة كوب صحن إبريق مقص مشط منشفة سجادة مروحة
""",
    "طبيعة وفضاء": """
شمس قمر نجمة كوكب مذنب مجرة سحابة مطر برق رعد ضباب ثلج جليد نهر بحر محيط
بحيرة شلال جبل تل واد صحراء غابة كهف جزيرة بركان زلزال إعصار شاطئ رمل
""",
    "مهن وأماكن": """
طبيب معلم مهندس نجار حداد خياط خباز طيار بحار رسام مصور مبرمج مزارع صياد
طباخ سائق مترجم محاسب حارس مكتبة مدرسة مستشفى مطار محطة متحف مسرح حديقة مصنع سوق فندق
""",
    "أطعمة ومطبخ": """
خبز أرز معكرونة جبن حليب زبدة عسل مربى شوربة سلطة كعكة بسكويت فطيرة بيتزا
تمر كبسة مندي شاورما فلافل حمص زبادي بيض سمك دجاج شاي قهوة عصير فول كنافة لقيمات
""",
    "مدن ونقل": """
الرياض جدة تبوك مكة المدينة أبها حائل الدمام الدوحة دبي مسقط القاهرة المنامة بيروت
باريس لندن روما مدريد طوكيو بكين سيول قطار ترام حافلة سيارة دراجة طائرة سفينة قارب صاروخ
""",
}

def normalize(text):
    text = unicodedata.normalize("NFKC", str(text))
    text = "".join(c for c in text if unicodedata.category(c) not in ("Mn","Me","Cf") and c != "ـ")
    return text.translate(str.maketrans("أإآٱىةؤئ","اااايهوي")).strip().lower()

WORDS = tuple((category, word) for category, words in CATEGORIES.items() for word in words.split())
# Distinguish a one-word answer from a sentence, digit or pasted payload.
def single_word(text):
    return bool(re.fullmatch(r"[\u0621-\u063a\u0641-\u064a]+", normalize(text)))

def variants(word):
    n=normalize(word)
    return {n, n[2:] if n.startswith("ال") else "ال"+n}

def correct(guess, target):
    return single_word(guess) and normalize(guess) in variants(target)

def guess_key(word):
    n=normalize(word)
    return n[2:] if n.startswith("ال") and len(n)>3 else n

def leaks(hint, target):
    # Match the answer as a word, common attached particles, possessives,
    # or a sequence of split letters. Do not reject unrelated longer words
    # merely because an answer happens to be part of them (مطر / مطرقة).
    words=re.findall(r"[\u0621-\u063a\u0641-\u064a]+",normalize(hint))
    forms=variants(target)
    prefixes=("","و","ف","ب","ك","ل","وب","فب","ول","فل","وك","فك")
    suffixes=("","ه","ها","هم","هن","هما","نا","ك","كم","كن","ي")
    blocked={prefix+form+suffix for form in forms for prefix in prefixes for suffix in suffixes}
    core=guess_key(target)
    # ل + ال drops the article's alif.
    blocked.update(prefix+"لل"+core+suffix for prefix in ("","و","ف") for suffix in suffixes)
    max_len=max(map(len,blocked))
    for i in range(len(words)):
        piece=""
        for j in range(i,len(words)):
            piece+=words[j]
            if len(piece)>max_len:break
            if piece in blocked:return True
    return False

assert len(WORDS) >= 200
assert len({normalize(w) for _,w in WORDS}) == len(WORDS)
assert all(single_word(w) for _,w in WORDS)
