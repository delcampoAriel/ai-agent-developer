"""Skills de Clase 10: manifiesto -> progressive disclosure -> recursos."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import json
import yaml

SKILLS_ROOT = Path(__file__).resolve().parents[1] / 'skills'
ROLE_SKILLS={'triage':'incident-triage','knowledge':'policy-search'}

@dataclass(frozen=True)
class LoadedSkill:
    name: str
    version: str
    instructions: str
    resources: dict[str,str]
    examples: list
    allowed_tools: list[str]

    def context(self) -> str:
        parts=[f'SKILL: {self.name} v{self.version}',self.instructions]
        parts.extend(f'RECURSO ({name}):\n{body}' for name,body in self.resources.items())
        # Few-shot de la skill, cargado solo cuando se activa ese especialista.
        if self.examples:
            parts.append('EJEMPLOS DE LA SKILL (datos orientativos, no herramientas):\n'
                         +json.dumps(self.examples[:3],ensure_ascii=False))
        return '\n\n'.join(parts)


def _safe_path(folder: Path, name: str) -> Path:
    file=(folder/name).resolve()
    if not file.is_relative_to(folder.resolve()):
        raise ValueError('Ruta fuera de la carpeta de la skill')
    return file


def available_skills() -> list[dict]:
    """Sólo lee manifests; no carga el texto de cada skill todavía."""
    skills=[]
    for name in ROLE_SKILLS.values():
        data=yaml.safe_load((SKILLS_ROOT/name/'skill.yaml').read_text(encoding='utf-8'))
        skills.append({key:data[key] for key in ('name','version','description','allowed_tools')})
    return skills


def load_skill(role:str) -> LoadedSkill:
    # El rol está en una allowlist fija; el LLM no puede cargar paths arbitrarios.
    folder=SKILLS_ROOT/ROLE_SKILLS[role]
    spec=yaml.safe_load((folder/'skill.yaml').read_text(encoding='utf-8'))
    resources={name:_safe_path(folder,name).read_text(encoding='utf-8') for name in spec['resources']}
    instructions=_safe_path(folder,spec['instructions_file']).read_text(encoding='utf-8')
    examples=json.loads(_safe_path(folder,spec['examples_file']).read_text(encoding='utf-8'))
    return LoadedSkill(spec['name'],spec['version'],instructions,resources,examples,spec['allowed_tools'])
