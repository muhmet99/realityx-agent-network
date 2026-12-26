from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from auth import User, current_user

router = APIRouter(prefix="/v1", tags=["daily-content"])

# Arabic text is shown verbatim; Persian explanatory translation is intentionally
# not generated or paraphrased here. The Quran.com link opens the source verse.
AYAT = [
    {"key": "94:5", "surah": "الشرح", "text": "فَإِنَّ مَعَ الْعُسْرِ يُسْرًا"},
    {"key": "94:6", "surah": "الشرح", "text": "إِنَّ مَعَ الْعُسْرِ يُسْرًا"},
    {"key": "20:114", "surah": "طه", "text": "وَقُل رَّبِّ زِدْنِي عِلْمًا"},
    {"key": "3:139", "surah": "آل عمران", "text": "وَلَا تَهِنُوا وَلَا تَحْزَنُوا وَأَنتُمُ الْأَعْلَوْنَ إِن كُنتُم مُّؤْمِنِينَ"},
    {"key": "13:28", "surah": "الرعد", "text": "الَّذِينَ آمَنُوا وَتَطْمَئِنُّ قُلُوبُهُم بِذِكْرِ اللَّهِ ۗ أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ"},
    {"key": "2:152", "surah": "البقرة", "text": "فَاذْكُرُونِي أَذْكُرْكُمْ وَاشْكُرُوا لِي وَلَا تَكْفُرُونِ"},
    {"key": "93:5", "surah": "الضحى", "text": "وَلَسَوْفَ يُعْطِيكَ رَبُّكَ فَتَرْضَىٰ"},
    {"key": "29:69", "surah": "العنكبوت", "text": "وَالَّذِينَ جَاهَدُوا فِينَا لَنَهْدِيَنَّهُمْ سُبُلَنَا وَإِنَّ اللَّهَ لَمَعَ الْمُحْسِنِينَ"},
    {"key": "2:286", "surah": "البقرة", "text": "لَا يُكَلِّفُ اللَّهُ نَفْسًا إِلَّا وُسْعَهَا"},
    {"key": "65:3", "surah": "الطلاق", "text": "وَمَن يَتَوَكَّلْ عَلَى اللَّهِ فَهُوَ حَسْبُهُ"},
]

@router.get("/daily-ayah")
def daily_ayah(user: User = Depends(current_user)):
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    # Stable rotation: the displayed ayah changes at midnight Tehran time.
    day_number = today.toordinal()
    ayah = AYAT[day_number % len(AYAT)]
    return {**ayah, "date": today.isoformat(),
            "source": "Quran.com", "url": f"https://quran.com/{ayah['key']}"}
