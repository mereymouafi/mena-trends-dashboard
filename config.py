from datetime import date

COUNTRIES = {'SA':'Saudi Arabia','AE':'UAE','EG':'Egypt','QA':'Qatar','KW':'Kuwait','MA':'Morocco','DZ':'Algeria','IQ':'Iraq','JO':'Jordan','TN':'Tunisia'}
START = date(2022, 1, 1)
END = date(2026, 12, 31)
# Comparable multilingual keyword baskets; not exhaustive industry measurements.
INDUSTRIES = {
    'Sports & Football': 'كرة القدم + كرة السلة + football + basketball + foot + basket-ball',
    'Fitness & Gym': 'تمارين رياضية + نادي رياضي + gym + fitness + musculation + salle de sport',
    'Food & Beverages': 'مطاعم + قهوة + restaurants + coffee + restauration + café',
    'Beauty & Skincare': 'مكياج + العناية بالبشرة + makeup + skincare + maquillage + soins du visage',
    'Fashion & Apparel': 'ملابس + أزياء + clothing + fashion + vêtements + mode vestimentaire',
    'Travel & Tourism': 'سياحة + حجز فنادق + tourism + hotel booking + voyage + réservation hôtel',
    'Health & Wellness': 'تغذية صحية + صحة نفسية + healthy eating + mental health + alimentation saine + santé mentale',
    'Lifestyle': 'نمط الحياة + روتين يومي + lifestyle + daily routine + mode de vie + routine quotidienne',
    'Music': 'موسيقى + أغاني + music + songs + musique + chansons',
    'Movies & TV': 'أفلام + مسلسلات + movies + TV series + films + séries télévisées',
}
ANCHORS = ['Food & Beverages', 'Fashion & Apparel']
OTHER = [name for name in INDUSTRIES if name not in ANCHORS]
BATCHES = [ANCHORS + OTHER[i:i+3] for i in range(0, len(OTHER), 3)]
