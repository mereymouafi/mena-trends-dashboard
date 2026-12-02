from datetime import datetime, date, timezone, timedelta
from dateutil.relativedelta import relativedelta

COUNTRIES = {'SA':'Saudi Arabia','AE':'UAE','EG':'Egypt','QA':'Qatar','KW':'Kuwait','MA':'Morocco','DZ':'Algeria','IQ':'Iraq','JO':'Jordan','TN':'Tunisia'}
MIN_DATE = date(2004, 1, 1)
END = datetime.now(timezone.utc).date() - timedelta(days=1)
START = END - relativedelta(months=5)

# Curated seed terms, not measured popularity or an exhaustive industry vocabulary.
# Four baskets per industry. Arabic, English and French are deliberately mixed.
# Each basket is one OR query, limited to 100 characters by SerpApi.
KEYWORDS = {
    'Sports & Football': {
        'Football': 'كرة القدم|مباريات|أهداف|دوري|football|soccer|match foot|foot',
        'Other team sports': 'كرة السلة|كرة اليد|كرة الطائرة|basketball|handball|volleyball|rugby|basket',
        'Individual sports': 'تنس|سباق|ملاكمة|غولف|tennis|boxing|golf|athlétisme',
        'Competitions': 'كأس العالم|دوري الأبطال|بطولة|نتائج المباريات|World Cup|championship|score foot|tournoi',
    },
    'Fitness & Gym': {
        'Exercise': 'تمارين|لياقة|تمارين منزلية|gym|fitness|workout|exercice|cardio',
        'Strength': 'كمال الأجسام|رفع الأثقال|عضلات|bodybuilding|weights|strength training|musculation|haltères',
        'Training styles': 'يوغا|بيلاتس|تمارين مقاومة|جري|yoga|pilates|running|crossfit',
        'Equipment & coaching': 'مدرب شخصي|أثقال|بروتين رياضي|gym gear|coach sportif|tapis roulant|dumbbells|créatine',
    },
    'Food & Beverages': {
        'Dining': 'مطاعم|مقهى|مطعم|وجبات|restaurant|café|food|takeaway',
        'Drinks': 'قهوة|شاي|عصير|مشروبات|coffee|tea|juice|boisson',
        'Cuisine': 'وصفات|طبخ|حلويات|مخبوزات|recipe|cooking|dessert|cuisine',
        'Food products': 'بيتزا|برجر|شاورما|شوكولاتة|pizza|burger|chocolat|pâtisserie',
    },
    'Beauty & Skincare': {
        'Makeup': 'مكياج|روج|ماسكارا|كحل|makeup|lipstick|mascara|maquillage',
        'Skin': 'العناية بالبشرة|مرطب|واقي شمس|سيروم|skincare|sunscreen|serum|crème',
        'Hair': 'شامبو|عناية بالشعر|صبغة شعر|تساقط الشعر|shampoo|haircare|coiffure|shampoing',
        'Fragrance & care': 'عطور|عطر|بخور|مستحضرات تجميل|perfume|cosmetics|parfum|beauté',
    },
    'Fashion & Apparel': {
        'Clothing': 'ملابس|أزياء|فساتين|عبايات|clothing|fashion|robe|vêtements',
        'Footwear & accessories': 'أحذية|حقائب|نظارات شمسية|مجوهرات|shoes|handbag|bijoux|chaussures',
        'Styles': 'حجاب|جلابيات|جينز|ملابس رجالية|hijab|jeans|streetwear|mode homme',
        'Shopping & outfits': 'ملابس نسائية|تنسيق ملابس|قمصان|معاطف|outfit|tshirt|manteau|boutique mode',
    },
    'Travel & Tourism': {
        'Destinations': 'سياحة|سفر|رحلات|وجهات سياحية|tourism|travel|voyage|tourisme',
        'Accommodation': 'فنادق|منتجعات|حجز فندق|شقق فندقية|hotel|resort|hôtel|hébergement',
        'Transport & booking': 'طيران|تذاكر طيران|حجز سفر|رحلات جوية|flights|airline|billet avion|vols',
        'Experiences': 'عطلة|تخييم|رحلة سياحية|جولات|vacation|camping|excursion|vacances',
    },
    'Health & Wellness': {
        'Nutrition': 'تغذية|أكل صحي|حمية|فيتامينات|nutrition|diet|vitamins|alimentation',
        'Mental wellness': 'صحة نفسية|قلق|تأمل|توتر|mental health|meditation|anxiety|stress',
        'General care': 'صحة|طبيب|عيادة|تحاليل طبية|health|doctor|médecin|santé',
        'Sleep & prevention': 'نوم صحي|مناعة|فحص طبي|صحة القلب|sleep health|immunity|prévention|sommeil',
    },
    'Lifestyle': {
        'Daily living': 'نمط الحياة|روتين يومي|تنظيم الوقت|عادات يومية|lifestyle|daily routine|routine|habitudes',
        'Home & decor': 'ديكور|أثاث|تنظيم المنزل|تصميم داخلي|decor|furniture|décoration|maison',
        'Personal growth': 'تطوير الذات|إنتاجية|أهداف شخصية|تحفيز|self improvement|productivity|motivation|bien-être',
        'Hobbies & leisure': 'هوايات|تصوير|أشغال يدوية|قراءة|hobbies|photography|loisirs|lecture',
    },
    'Music': {
        'Songs & listening': 'موسيقى|أغاني|أغنية|طرب|music|songs|musique|chansons',
        'Genres': 'راب|موسيقى شعبية|موسيقى كلاسيكية|هيب هوب|rap|pop music|hip hop|jazz',
        'Artists & releases': 'مطرب|مغني|ألبوم|أغاني جديدة|singer|album|chanteur|single',
        'Live & instruments': 'حفلات موسيقية|عود|بيانو|جيتار|concert|guitar|piano|festival musique',
    },
    'Movies & TV': {
        'Films': 'أفلام|فيلم|سينما|أفلام جديدة|movies|cinema|films|film',
        'Series': 'مسلسلات|مسلسل|دراما|مسلسلات رمضان|TV series|drama|séries|feuilleton',
        'Streaming & shows': 'شاهد نت|نتفليكس|برامج تلفزيونية|منصات بث|Netflix|Shahid|streaming|émission TV',
        'Genres & releases': 'أفلام رعب|أفلام أكشن|كوميديا|وثائقي|horror movie|action movie|comedy|documentaire',
    },
}

def build_query(terms):
    query = '+'.join(f'"{term}"' if ' ' in term else term for term in terms.split('|'))
    if len(query) > 100:
        raise ValueError(f'Basket exceeds SerpApi 100-character limit: {query} ({len(query)})')
    return query

INDUSTRIES = {industry: ' | '.join(groups) for industry, groups in KEYWORDS.items()}
QUERY_GROUPS = {f'{industry} / {theme}': build_query(terms) for industry, groups in KEYWORDS.items() for theme, terms in groups.items()}
INDUSTRY_GROUPS = {industry: [f'{industry} / {theme}' for theme in groups] for industry, groups in KEYWORDS.items()}
ANCHORS = ['Food & Beverages / Dining', 'Fashion & Apparel / Clothing']
OTHER = [name for name in QUERY_GROUPS if name not in ANCHORS]
BATCHES = [ANCHORS + OTHER[i:i+3] for i in range(0, len(OTHER), 3)]
