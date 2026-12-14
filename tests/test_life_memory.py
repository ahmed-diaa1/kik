"""اختبارات الذاكرة: ذاكرتين، تصحيح بيثبت، استرجاع أمين، وبقاء بعد موديل جديد."""
from __future__ import annotations

from dataclasses import replace

from kik.life_memory import LifeMemory


def test_two_memories_are_separate(settings):
    memory = LifeMemory(settings)
    memory.add("life", "أخويا اسمه كريم وبيدرس هندسة", people=["كريم"])
    memory.add("tasks", "بشتغل على مشروع الشبكات، اتسلم الجمعة")
    assert len(memory.all("life")) == 1
    assert len(memory.all("tasks")) == 1
    assert "هندسة" in memory.all("life")[0].text


def test_entries_are_plain_files(settings):
    memory = LifeMemory(settings)
    memory.add("life", "امتحان الشبكات يوم 20")
    path = settings.memory_dir / "life"
    files = list(path.glob("*.md"))
    assert files and "امتحان الشبكات" in files[0].read_text(encoding="utf-8")


def test_recall_by_meaning(settings):
    memory = LifeMemory(settings)
    memory.add("life", "المشكلة في السيرفر كانت من الـ DNS")
    ok, entries = memory.recall("عطل السيرفر")
    assert ok and entries


def test_recall_says_it_does_not_remember(settings):
    memory = LifeMemory(settings)
    memory.add("life", "بيحب القهوة السادة")
    ok, entries = memory.recall("السفر لأسوان")
    assert ok and entries == []
    assert "مش فاكر" in memory.format(entries, "السفر لأسوان")


def test_correction_sticks(settings):
    memory = LifeMemory(settings)
    memory.add("life", "امتحان الشبكات يوم 20")
    entry = memory.all("life")[0]
    ok, message = memory.correct(entry.id, "امتحان الشبكات يوم 27", reason="الجدول اتغير")
    assert ok, message
    assert entry.id not in [item.id for item in memory.all("life")]
    ok, entries = memory.recall("امتحان الشبكات")
    texts = " ".join(item.text for item in entries)
    assert "27" in texts and "20" not in texts


def test_forget_removes_entry(settings):
    memory = LifeMemory(settings)
    memory.add("tasks", "وعدت زميلي إني أبعت التقرير")
    entry = memory.all("tasks")[0]
    ok, message = memory.forget(entry.id)
    assert ok, message
    assert memory.all("tasks") == []


def test_browser_shows_ids(settings):
    memory = LifeMemory(settings)
    memory.add("life", "أخويا كريم")
    text = memory.browser()
    assert "memory_forget" in text and "life" in text


def test_survives_model_change_and_new_session(settings):
    """الذاكرة ملفات: جلسة جديدة بموديل مختلف بتلاقيها."""
    LifeMemory(settings).add("life", "بيجهز لسفرة أسوان في يناير")
    new_session = replace(settings, model="openai:gpt-4o-mini")
    memory = LifeMemory(new_session)
    ok, entries = memory.recall("أسوان")
    assert ok and entries
    assert "يناير" in entries[0].text


def test_prompt_block_is_small_and_relevant(settings):
    memory = LifeMemory(settings)
    for index in range(20):
        memory.add("life", f"تفصيلة رقم {index} عن يوم عادي")
    memory.add("life", "امتحان الشبكات يوم 20 ومحتاج مراجعة")
    block = memory.prompt_block("امتحان الشبكات", limit=3)
    assert "امتحان الشبكات" in block
    assert block.count("\n") <= 3
