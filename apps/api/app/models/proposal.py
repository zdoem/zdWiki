from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field

class ProposalObject(BaseModel):
    id: str
    source_id: str
    action: str
    target_object_id: Optional[str] = None
    reason: str = ""
    status: str = "pending"  # pending, applying, approved, rejected
    candidate_id: str
    candidate_type: str
    candidate_title: str
    candidate_summary: str = ""
    candidate_domains: List[str] = Field(default_factory=list)
    candidate_tags: List[str] = Field(default_factory=list)
    candidate_relations: Dict[str, List[str]] = Field(default_factory=dict)
    candidate_sources: List[str] = Field(default_factory=list)
    candidate_lifecycle_status: str = "current"
    candidate_knowledge_stability: str = "medium"
    candidate_knowledge_scope: str = "implementation_specific"
    candidate_verification_status: str = "source_backed"
    candidate_technology: Optional[Dict[str, Any]] = None
    candidate_version: Optional[Dict[str, Any]] = None
    candidate_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    candidate_temporal: Optional[Dict[str, Any]] = None
    candidate_replaced_by: List[str] = Field(default_factory=list)
    candidate_superseded_by: List[str] = Field(default_factory=list)
    applied_id: Optional[str] = None
    applied_revision: Optional[str] = None
    source_revision: Optional[str] = None
    target_revision: Optional[str] = None
    revision_checked: bool = False
    candidate_data: Dict[str, Any] = Field(default_factory=dict)
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    body: str = ""

    @classmethod
    def from_candidate(cls, candidate, **kwargs):
        from uuid import uuid4
        fields = {"candidate_"+k: v for k,v in candidate.model_dump(mode="json").items() if "candidate_"+k in cls.model_fields}
        return cls(id="prop-"+uuid4().hex, **fields, candidate_data=candidate.model_dump(mode="json", exclude={"file_path", "body"}),
                   body=candidate.body, revision_checked=True, **kwargs)

    def to_candidate(self):
        from app.models.knowledge import KnowledgeObject
        if self.candidate_data:
            # Markdown body is canonical, including legacy proposals with a
            # duplicated body in frontmatter. Verification hashes are rechecked
            # by the approval gate against this actual reviewed content.
            return KnowledgeObject(**{**self.candidate_data, 'body': self.body})
        fields = {k.removeprefix("candidate_"): v for k,v in self.model_dump().items() if k.startswith("candidate_") and k != "candidate_data"}
        return KnowledgeObject(**fields, body=self.body)
