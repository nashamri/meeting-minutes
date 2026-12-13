from dataclasses import dataclass, field


ATTENDANCE_OPTIONS = ["حاضر", "حضرت", "لم يحضر", "لم تحضر"]


@dataclass
class Member:
    name: str = ""
    role: str = "عضواً"
    attendance: str = "حاضر"
    excuse: str = "-"


@dataclass
class Article:
    title: str = ""
    body: str = ""
    decision: str = ""
    legal_refs: str = ""
    target: str = ""
    # code of the file that the app does not edit (a helper such as #let hl, other imports), written back as it was
    extra: str = ""
    # withdrawn in the meeting (نُسحب): kept, but its #include is commented out in main.typ
    withdrawn: bool = False
    # the file of the topic in articles/ (without .typ), as it was read or written: the letters point to it, and follow it when a save renames it
    file: str = ""


@dataclass
class Meeting:
    name: str = ""
    number: str = ""
    number_num: str = ""
    date: str = ""
    time: str = ""
    time_digital: str = ""
    academic_year: str = ""
    members: list[Member] = field(default_factory=list)
    articles: list[Article] = field(default_factory=list)
    approval_text: str = ""
    invitees: str = "لا يوجد"
    closing_notes: str = ""
