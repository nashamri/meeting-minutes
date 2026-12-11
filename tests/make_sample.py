"""Writes a made-up meeting and a config that lists it: run with HOME pointing at a throwaway folder."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main
from models import Article, Meeting, Member
from typst_io import write_meeting
from typst_tables import new_table, serialize_table

table = new_table(rows=3, columns=3)
for cell, text in zip(table.cells, ["الاسم", "المقرر", "الساعات", "سارة", "رياضيات", "3", "خالد", "فيزياء", "4"]):
    cell.content = text

meeting = Meeting(
    name="مجلس القسم", number="الثالثة", number_num="03", date="11 / 12 / 2026 م",
    time="الحادية عشرة صباحاً", time_digital="11:00", academic_year="1448هـ",
    members=[Member("د. أحمد العلي", "رئيساً", "حاضر", "-"), Member("د. فاطمة الزهراني", "عضواً", "حضرت", "-"),
             Member("د. يوسف القحطاني", "أميناً", "لم يحضر", "إجازة")],
    articles=[
        Article("توزيع المقررات للفصل القادم",
                "ناقش المجلس توزيع المقررات الدراسية على أعضاء هيئة التدريس:\n- المقررات الأساسية\n- المقررات الاختيارية\n\n"
                + serialize_table(table),
                "أوصى المجلس بالموافقة على التوزيع المقترح.", "المادة (35) من اللائحة.", "عمادة القبول والتسجيل"),
        Article("طلب تأجيل الدراسة", "اطلع المجلس على طلب الطالب المقدم بتاريخ 1 / 12 / 2026.",
                "الموافقة على الطلب.", "المادة (14).", "المجلس العلمي"),
    ],
)
folder = main.load_meetings_root() / "مجلس القسم" / "1448هـ" / "03" / "المحضر"
write_meeting(meeting, folder)
main.add_recent_meeting(folder)
print(folder)
