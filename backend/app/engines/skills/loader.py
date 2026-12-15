"""Skill Registry & Loader dinâmico a partir da pasta skills/."""

from __future__ import annotations

from pathlib import Path
import re
import unicodedata
from functools import lru_cache
import yaml

from app.config import settings
from app.contracts.schemas import SkillContract


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    plain = re.sub(r"\b(vc|c)\s+\+\+", r"\1++", plain)
    return " ".join(re.findall(r"[^\W_]+(?:\+\+|#)?", plain))


@lru_cache(maxsize=2048)
def phrase(text: str) -> str:
    return normalize(text)


class SkillRegistry:
    def __init__(self, skills_dir: Path | None = None) -> None:
        self.skills_dir = skills_dir or settings.skills_dir
        self._skills: dict[str, SkillContract] = {}
        self.reload()

    def reload(self) -> None:
        self._skills.clear()
        if not self.skills_dir.exists():
            return
        for folder in sorted(self.skills_dir.iterdir()):
            if not folder.is_dir():
                continue
            meta_file = folder / "skill.yaml"
            inst_file = folder / "instructions.md"
            if not meta_file.exists():
                continue
            data = yaml.safe_load(meta_file.read_text(encoding="utf-8")) or {}
            instructions = inst_file.read_text(encoding="utf-8").strip() if inst_file.exists() else ""
            skill = SkillContract(
                id=data.get("id") or folder.name,
                name=data.get("name") or folder.name,
                description=data.get("description") or "",
                category=data.get("category") or "general",
                version=str(data.get("version") or "1.0.0"),
                instructions=instructions,
                required_tools=list(data.get("required_tools") or []),
                triggers=[str(t).lower() for t in (data.get("triggers") or [])],
                priority=int(data.get("priority", 50)),
                enabled=bool(data.get("enabled", True)),
            )
            self._skills[skill.id] = skill

    def list_skills(self) -> list[SkillContract]:
        return sorted(self._skills.values(), key=lambda s: s.priority, reverse=True)

    def set_enabled(self, skill_id: str, enabled: bool) -> bool:
        if skill_id not in self._skills:
            return False
        self.update_skill(skill_id, enabled=enabled)
        return True

    def update_skill(
        self,
        skill_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        category: str | None = None,
        priority: int | None = None,
        triggers: list[str] | None = None,
        required_tools: list[str] | None = None,
        instructions: str | None = None,
        enabled: bool | None = None,
    ) -> SkillContract | None:
        if skill_id not in self._skills:
            return None
        folder = None
        for cand in self.skills_dir.iterdir():
            if cand.is_dir():
                meta_f = cand / "skill.yaml"
                if meta_f.exists():
                    data = yaml.safe_load(meta_f.read_text(encoding="utf-8")) or {}
                    if (data.get("id") or cand.name) == skill_id:
                        folder = cand
                        break
        if folder is None:
            folder = self.skills_dir / skill_id
            folder.mkdir(parents=True, exist_ok=True)
        meta_file = folder / "skill.yaml"
        inst_file = folder / "instructions.md"
        existing = self._skills[skill_id]
        data = yaml.safe_load(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
        data = data or {}
        data["id"] = skill_id
        data["enabled"] = existing.enabled if enabled is None else enabled
        data["name"] = name if name is not None else existing.name
        data["description"] = description if description is not None else existing.description
        data["category"] = category if category is not None else existing.category
        data["priority"] = int(priority) if priority is not None else existing.priority
        data["triggers"] = [str(t).strip().lower() for t in triggers if str(t).strip()] if triggers is not None else existing.triggers
        data["required_tools"] = [str(t).strip() for t in required_tools if str(t).strip()] if required_tools is not None else existing.required_tools
        meta_file.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        if instructions is not None:
            inst_file.write_text(instructions.strip() + "\n", encoding="utf-8")
        self.reload()
        return self._skills.get(skill_id)

    def search(self, query: str, *, catalog: bool = False) -> list[SkillContract]:
        """Pontua expressões inteiras. A prioridade desempata evidências equivalentes."""
        text = normalize(query)
        if not text:
            return []
        words = set(text.split())
        ranked = []
        for skill in self.list_skills():
            if not skill.enabled:
                continue
            terms = {phrase(t) for t in skill.triggers}
            matches = [t for t in terms if t and f" {t} " in f" {text} "]
            score = 0
            if matches:
                score = 10 * max(len(t.split()) for t in matches) + min(5, len(matches))
            else:
                # Fallback flexível para plurais e conjugações em PT-BR (radicais >= 5 chars)
                stem_hits = 0
                for t in terms:
                    if not t or " " in t or len(t) < 4:
                        continue
                    for word in words:
                        if word in {f"{t}s", f"{t}es"}:
                            stem_hits += 1
                            continue
                        common = 0
                        for left, right in zip(t, word):
                            if left != right:
                                break
                            common += 1
                        shorter = min(len(t), len(word))
                        # Accept close conjugations such as "pesquise" and
                        # "pesquisar", but reject coincidental prefixes such
                        # as "responda" and "responsivo".
                        if (
                            abs(len(t) - len(word)) <= 3
                            and common >= 4
                            and common / shorter >= 0.9
                        ):
                            stem_hits += 1
                if stem_hits:
                    score = 6 + min(5, stem_hits)
            if catalog:
                if text in (phrase(skill.id), phrase(skill.name)):
                    score += 100
                labels = set(phrase(f"{skill.name} {skill.category} {skill.description}").split())
                score += min(5, sum(len(w) >= 4 for w in words & labels))
            if score:
                ranked.append((score, skill))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [skill for _, skill in ranked]

    def select_relevant(self, prompt: str, manual_ids: list[str] | None = None) -> list[SkillContract]:
        selected = {sid: self._skills[sid] for sid in manual_ids or []
                    if sid in self._skills and self._skills[sid].enabled}
        for skill in self.search(prompt):
            selected.setdefault(skill.id, skill)
        return list(selected.values())[:3]
