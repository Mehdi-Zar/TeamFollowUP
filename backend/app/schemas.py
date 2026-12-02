"""Pydantic schemas - the API's request and response contracts.

These models validate incoming JSON and shape outgoing JSON; they are the
boundary between the HTTP layer and the SQLAlchemy models in :mod:`.models`.
A consistent naming convention runs through the file:

  * ``<Entity>Create`` - body to create a row (required fields present).
  * ``<Entity>Update`` - partial edit; every field is Optional so only the
    provided keys are changed (PATCH semantics).
  * ``<Entity>Out``    - response model, usually built from an ORM object via
    ``from_attributes`` (see :class:`ORMModel`).
  * ``<Entity>In``     - a non-CRUD input payload (actions, filters, config).

The ``Literal`` aliases below centralise the small enumerations shared across
schemas so allowed values stay consistent between input and output.
"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

# --- Shared enumerations (constrain fields to a fixed, validated value set) ---
Role = Literal["admin", "tribe_leader", "squad_leader", "member"]
Rag = Literal["green", "amber", "red"]
RoadmapStatus = Literal["on_track", "at_risk", "blocked", "done"]
DependencyKind = Literal["text", "squad", "tribe"]
# Early Access | General Availability | Not a product release | Other (named in
# release_stage_other). NP and OT are drawn without a tag.
ReleaseStage = Literal["EA", "GA", "NP", "OT"]
QuarterHealth = Literal["on_track", "at_risk", "blocked"]
Trend = Literal["on_target", "under_pressure", "missed"]
Quarter = Literal[1, 2, 3, 4]
# La portee d un engagement: fixe par le management, ou pris par la squad.
OtdScope = Literal["management", "squad"]
# Open-ended: "product" (roadmap) and "transverse" (initiatives/OTD) ship today, but
# any custom type key is accepted so new squad types can be added without a schema change.
SquadType = str
OtdStatus = Literal["on_track", "at_risk", "late", "delivered", "delivered_late",
                    "not_delivered", "cancelled", "unscoped"]
# What can be declared by hand for an OTD whose story happened before the tool.
OtdDeclared = Literal["delivered", "delivered_late", "not_delivered"]


class ORMModel(BaseModel):
    """Base for response schemas that are serialized directly from ORM objects.

    ``from_attributes=True`` lets Pydantic read values off SQLAlchemy model
    instances (attribute access) instead of requiring a dict, so routers can
    return ORM rows and have them validated/serialized automatically.
    """
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class LoginIn(BaseModel):
    """Credentials submitted to the local (password) login endpoint."""
    email: str
    password: str


class LoginMethodOut(BaseModel):
    """One way in, as the sign-in page should present it."""
    key: str
    enabled: bool
    label: str = ""
    hint: str = ""
    logo: str = ""
    primary: bool = False


class AuthConfig(BaseModel):
    """What the unauthenticated sign-in page needs to draw itself.

    The two ``*_enabled`` flags stay for compatibility; ``methods`` is what the
    page actually renders, in order, with the wording and logo an administrator
    chose. ``password_mode`` says whether the local form is shown, folded behind a
    link, or reserved to whoever holds the secret link.
    """
    oidc_enabled: bool
    saml_enabled: bool
    intro: str = ""
    methods: list[LoginMethodOut] = []
    password_mode: str = "visible"


class UserOut(ORMModel):
    """Public view of a user account returned by the API."""
    id: int
    email: str
    display_name: str
    role: str  # built-in role or custom persona key
    status: str = "active"  # pending | active | disabled
    tribe_id: Optional[int] = None
    is_break_glass: bool
    auth_subject: Optional[str] = None
    created_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None
    # The caller's "don't show the getting-started guide at startup" choice.
    hide_getting_started: bool = False


class MeOut(UserOut):
    """The signed-in account, plus whether a licence keeps it out (licensing.py)."""
    licence_blocked: bool = False


# ---------- Access approval (SSO provisioning) ----------
class AccessRequestOut(ORMModel):
    """A pending SSO-provisioned account awaiting an admin's validation."""
    id: int
    email: str
    display_name: str
    role: str  # role proposed at provisioning (from IdP groups), pre-validation
    auth_subject: Optional[str] = None
    created_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None


class AccessApproveIn(BaseModel):
    """Admin decision when validating a pending account: final role and placement."""
    role: str
    tribe_id: Optional[int] = None
    squad_id: Optional[int] = None


class UserCreate(BaseModel):
    """Fields to create a user account manually (password optional for SSO-only users)."""
    email: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    role: str = "member"
    tribe_id: Optional[int] = None
    password: Optional[str] = None


class UserUpdate(BaseModel):
    """Partial edit of a user account; only provided fields are changed."""
    display_name: Optional[str] = None
    role: Optional[str] = None
    tribe_id: Optional[int] = None
    password: Optional[str] = None
    # An SSO account gets a local password only when the admin says so.
    allow_local_password: Optional[bool] = None


# ---------- Tribe (tenant) ----------
class TribeCreate(BaseModel):
    """Fields to create a tribe, optionally promoting a user to lead it."""
    name: str = Field(min_length=1)
    description: Optional[str] = None
    display_order: int = 0
    leader_user_id: Optional[int] = None  # promote this user to tribe leader of the new tribe


class TribeUpdate(BaseModel):
    """Partial edit of a tribe."""
    name: Optional[str] = None
    description: Optional[str] = None
    display_order: Optional[int] = None


class TribeOut(ORMModel):
    """Tribe as returned by the API."""
    id: int
    name: str
    description: Optional[str] = None
    display_order: int
    # How many squads it counts (the org chart's tribe chips show it to everyone).
    squads_count: int = 0
    # Its tribe leaders' names (Administration > Tribes shows who leads it).
    leaders: list[str] = []


# ---------- Roadmap item (jalon) ----------
class DependencyIn(BaseModel):
    """One dependency of a milestone: a squad, a tribe, or free text."""
    kind: DependencyKind
    squad_id: Optional[int] = None
    tribe_id: Optional[int] = None
    text: Optional[str] = Field(default=None, max_length=500)


class DependencyOut(DependencyIn):
    label: Optional[str] = None  # the squad or tribe name, or the text


class RoadmapItemCreate(BaseModel):
    """Fields to create a roadmap milestone; theme and release_stage are mandatory here."""
    squad_id: int
    year: int
    quarter: Quarter
    title: str = Field(min_length=1)
    theme: str = Field(min_length=1, max_length=120)  # mandatory, reusable grouping
    release_stage: ReleaseStage = "EA"  # mandatory EA/GA stage
    release_stage_other: Optional[str] = Field(default=None, max_length=80)
    description: Optional[str] = None
    success_criteria: Optional[str] = None
    user_benefit: Optional[str] = None
    dependencies: Optional[str] = None
    dependency_kind: Optional[DependencyKind] = None
    dependency_squad_id: Optional[int] = None
    dependency_tribe_id: Optional[int] = None
    risks: Optional[str] = None
    owner: Optional[str] = None
    status: RoadmapStatus = "on_track"
    display_order: int = 0
    # The OTD this milestone delivers, management and squad, picked on the milestone
    # itself (see RoadmapItemUpdate).
    otd_id: Optional[int] = None
    squad_otd_id: Optional[int] = None
    # Every dependency; when given it replaces the single dependency_* fields.
    dependency_list: Optional[list[DependencyIn]] = None


class RoadmapItemUpdate(BaseModel):
    """Partial edit of a roadmap milestone.

    ``otd_id`` (engagement management) et ``squad_otd_id`` (engagement de la
    squad) se choisissent aussi depuis le jalon. Ce n'est pas un second lien: le
    jalon et l'ecran de l'OTD ecrivent la meme colonne, donc ils ne peuvent pas se
    contredire, ils montrent la meme chose de deux cotes. ``initiative_id``, lui,
    reste pose du seul cote de l'initiative."""
    title: Optional[str] = None
    theme: Optional[str] = Field(default=None, min_length=1, max_length=120)
    release_stage: Optional[ReleaseStage] = None
    release_stage_other: Optional[str] = Field(default=None, max_length=80)
    description: Optional[str] = None
    success_criteria: Optional[str] = None
    user_benefit: Optional[str] = None
    dependencies: Optional[str] = None
    dependency_kind: Optional[DependencyKind] = None
    dependency_squad_id: Optional[int] = None
    dependency_tribe_id: Optional[int] = None
    risks: Optional[str] = None
    owner: Optional[str] = None
    year: Optional[int] = None
    quarter: Optional[Quarter] = None
    status: Optional[RoadmapStatus] = None
    display_order: Optional[int] = None
    otd_id: Optional[int] = None
    squad_otd_id: Optional[int] = None
    dependency_list: Optional[list[DependencyIn]] = None


class RoadmapItemOut(ORMModel):
    """Roadmap milestone as returned; includes resolved dependency/OTD display labels."""
    id: int
    squad_id: int
    year: int
    quarter: int
    title: str
    theme: Optional[str] = None
    release_stage: ReleaseStage
    release_stage_other: Optional[str] = Field(default=None, max_length=80)
    description: Optional[str] = None
    success_criteria: Optional[str] = None
    user_benefit: Optional[str] = None
    dependencies: Optional[str] = None
    dependency_kind: Optional[DependencyKind] = None
    dependency_squad_id: Optional[int] = None
    dependency_tribe_id: Optional[int] = None
    dependency_label: Optional[str] = None  # resolved display label (squad/tribe name or free text)
    dependency_list: list[DependencyOut] = []  # every dependency, the first one mirrored above
    risks: Optional[str] = None
    owner: Optional[str] = None
    status: RoadmapStatus
    display_order: int
    initiative_id: Optional[int] = None  # set from the initiative side (tribe/admin)
    otd_id: Optional[int] = None  # the management commitment it delivers
    otd_label: Optional[str] = None  # resolved OTD title
    squad_otd_id: Optional[int] = None  # the squad's own commitment it delivers
    squad_otd_label: Optional[str] = None


# ---------- Initiative (tribe-level) & OTD ----------
class InitiativeCreate(BaseModel):
    """Fields to create a tribe-level strategic initiative."""
    tribe_id: int
    year: int
    title: str = Field(min_length=1, max_length=300)
    squad_id: Optional[int] = None
    owner: Optional[str] = None
    deadline: Optional[datetime] = None
    description: Optional[str] = None
    display_order: int = 0
    is_active: bool = True


class InitiativeUpdate(BaseModel):
    """Partial edit of an initiative."""
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    squad_id: Optional[int] = None
    owner: Optional[str] = None
    deadline: Optional[datetime] = None
    description: Optional[str] = None
    year: Optional[int] = None
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


class InitiativeOut(ORMModel):
    """Initiative as returned, with the assigned squad's name resolved for display."""
    id: int
    tribe_id: int
    year: int
    title: str
    squad_id: Optional[int] = None
    squad_name: Optional[str] = None
    owner: Optional[str] = None
    deadline: Optional[datetime] = None
    description: Optional[str] = None
    display_order: int
    is_active: bool


# Un engagement se lit d'un coup d'oeil dans la frise, les slides et les
# listes : au-dela, le titre est coupe ou repousse la mise en page.
OTD_TITLE_MAX = 30


class OtdCreate(BaseModel):
    """Fields to create an OTD.

    ``scope`` decides who owns it: ``management`` is fixed by the tribe leader,
    ``squad`` is taken by a squad leader on a squad they lead, and then
    ``squad_id`` is required.
    """
    tribe_id: int
    year: int
    title: str = Field(min_length=1, max_length=OTD_TITLE_MAX)
    description: Optional[str] = None
    committed_date: Optional[datetime] = None
    owner_user_id: Optional[int] = None  # the squad leader this OTD is assigned to
    display_order: int = 0
    scope: OtdScope = "management"
    squad_id: Optional[int] = None
    declared_status: Optional[OtdDeclared] = None
    declared_on: Optional[datetime] = None
    declared_note: Optional[str] = None


class OtdUpdate(BaseModel):
    """Partial edit of an OTD.

    ``scope`` is absent on purpose: it is fixed at creation. A squad leader able
    to turn their own commitment into a management one would be granting
    themselves write access to an object that is not theirs.
    """
    title: Optional[str] = Field(default=None, min_length=1, max_length=OTD_TITLE_MAX)
    description: Optional[str] = None
    committed_date: Optional[datetime] = None
    owner_user_id: Optional[int] = None
    year: Optional[int] = None
    display_order: Optional[int] = None
    # A status declared by hand; null goes back to the computed one.
    declared_status: Optional[OtdDeclared] = None
    declared_on: Optional[datetime] = None
    declared_note: Optional[str] = None
    # true cancels the OTD (a reason is required), false restores it.
    cancelled: Optional[bool] = None
    cancel_reason: Optional[str] = None


class OtdOut(ORMModel):
    """OTD as returned by the API."""
    id: int
    tribe_id: int
    year: int
    title: str
    description: Optional[str] = None
    committed_date: Optional[datetime] = None
    owner_user_id: Optional[int] = None
    display_order: int
    scope: OtdScope = "management"
    squad_id: Optional[int] = None
    initial_committed_date: Optional[datetime] = None
    declared_status: Optional[str] = None
    declared_on: Optional[datetime] = None
    declared_note: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    cancel_reason: Optional[str] = None
    carried_from_id: Optional[int] = None


class InitiativeMembers(BaseModel):
    """Les jalons qui servent une initiative (remplace l'ensemble courant)."""
    jalon_ids: list[int] = []


class OtdMembers(BaseModel):
    """Set of milestone ids that make up an OTD.

    With ``squad_id``, only that squad's part of the set is replaced: the
    milestones of other squads stay as they are. This is how the reporting
    people of a squad choose which of its milestones keep a management OTD,
    without touching the other squads' share."""
    jalon_ids: list[int] = []
    squad_id: Optional[int] = None


class OtdDelivery(BaseModel):
    """The delivery of an OTD, declared by whoever does the squad's reporting.

    ``delivered_on`` set: delivered that day, on time or late depending on the
    committed date. ``not_delivered`` true: not delivered (the date is then
    ignored). Neither: back to the status computed from the milestones."""
    delivered_on: Optional[datetime] = None
    not_delivered: bool = False
    note: Optional[str] = Field(default=None, max_length=2000)


class DependentItemOut(BaseModel):
    """A milestone in another squad that depends on the squad being viewed."""
    squad_id: int
    squad_name: str
    tribe_name: Optional[str] = None
    year: int
    quarter: int
    title: str
    status: RoadmapStatus
    via: DependencyKind  # 'squad' = direct, 'tribe' = via this squad's tribe


# ---------- Quarter progress ----------
class QuarterProgressIn(BaseModel):
    """Upsert the COMMENT that explains one quarter of a squad's year.

    The percentage is not typed in any more: it is derived from the quarter's
    milestones (``status.year_progress``, "the share of that quarter's jalons that
    are done") and that derived value is what every screen shows. Accepting a
    hand-entered number here stored something nobody read back, which is exactly
    the kind of figure that drifts from reality without anybody noticing.

    ``progress_pct`` stays accepted for an API caller that still sends it, and is
    otherwise filled with the derived value so what is stored matches what is
    shown.
    """
    year: int
    quarter: Quarter
    progress_pct: Optional[int] = Field(default=None, ge=0, le=100)
    comment: Optional[str] = None
    # None leaves it as it is; True is refused on a quarter that has jalons.
    not_applicable: Optional[bool] = None


class QuarterProgressOut(ORMModel):
    """A squad's quarterly progress entry as returned."""
    id: int
    squad_id: int
    year: int
    quarter: int
    progress_pct: int
    comment: Optional[str] = None
    not_applicable: bool = False


# ---------- KPI ----------
class KpiCreate(BaseModel):
    """Fields to create a KPI on a squad."""
    squad_id: int
    name: str = Field(min_length=1)
    unit: Optional[str] = None
    target_value: Optional[float] = None
    current_value: Optional[float] = None
    trend_status: Trend = "on_target"
    comment: Optional[str] = None


class KpiUpdate(BaseModel):
    """Partial edit of a KPI."""
    name: Optional[str] = None
    unit: Optional[str] = None
    target_value: Optional[float] = None
    current_value: Optional[float] = None
    trend_status: Optional[Trend] = None
    comment: Optional[str] = None


class KpiOut(ORMModel):
    """KPI as returned by the API."""
    id: int
    squad_id: int
    name: str
    unit: Optional[str] = None
    target_value: Optional[float] = None
    current_value: Optional[float] = None
    trend_status: Trend
    comment: Optional[str] = None


# ---------- Committee (governance / comitologie) ----------
CommitteeFrequency = Literal["daily", "weekly", "biweekly", "per_sprint", "monthly", "quarterly", "yearly", "on_demand", "other"]
Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class CommitteeCreate(BaseModel):
    """Fields to declare a recurring governance meeting for a squad."""
    squad_id: int
    name: str = Field(min_length=1)
    objective: Optional[str] = None
    frequency: CommitteeFrequency = "monthly"
    frequency_other: Optional[str] = None
    day_of_week: Optional[Weekday] = None
    time_of_day: Optional[str] = None
    duration_minutes: Optional[int] = None
    participants: Optional[str] = None
    is_active: bool = True
    display_order: int = 0


class CommitteeUpdate(BaseModel):
    """Partial edit of a committee."""
    name: Optional[str] = None
    objective: Optional[str] = None
    frequency: Optional[CommitteeFrequency] = None
    frequency_other: Optional[str] = None
    day_of_week: Optional[Weekday] = None
    time_of_day: Optional[str] = None
    duration_minutes: Optional[int] = None
    participants: Optional[str] = None
    is_active: Optional[bool] = None
    display_order: Optional[int] = None


class CommitteeOut(ORMModel):
    """Committee as returned by the API."""
    id: int
    squad_id: int
    name: str
    objective: Optional[str] = None
    frequency: CommitteeFrequency
    frequency_other: Optional[str] = None
    day_of_week: Optional[Weekday] = None
    time_of_day: Optional[str] = None
    duration_minutes: Optional[int] = None
    participants: Optional[str] = None
    is_active: bool
    display_order: int


# ---------- Member (person in a squad) ----------
class MemberCreate(BaseModel):
    """Fields to add a person to a squad's org chart.

    The email is the key to the login account (see memberlink): with it, the name
    is optional (first/last name, else the account's name, else read from the
    email). Without an email, a name is required."""
    squad_id: int
    full_name: Optional[str] = Field(default=None, max_length=255)
    first_name: Optional[str] = Field(default=None, max_length=120)
    last_name: Optional[str] = Field(default=None, max_length=120)
    email: Optional[str] = Field(default=None, max_length=255)
    role_title: Optional[str] = Field(default=None, max_length=255)
    user_id: Optional[int] = None
    manager_id: Optional[int] = None
    display_order: int = 0
    allocation_pct: int = Field(default=100, ge=0, le=100)


class MemberUpdate(BaseModel):
    """Partial edit of a squad member. A new email re-links the account."""
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    email: Optional[str] = Field(default=None, max_length=255)
    role_title: Optional[str] = Field(default=None, max_length=255)
    user_id: Optional[int] = None
    manager_id: Optional[int] = None
    display_order: Optional[int] = None
    allocation_pct: Optional[int] = Field(default=None, ge=0, le=100)


class MemberOut(ORMModel):
    """Squad member as returned by the API."""
    id: int
    squad_id: int
    full_name: str
    role_title: Optional[str] = None
    email: Optional[str] = None
    user_id: Optional[int] = None
    manager_id: Optional[int] = None
    display_order: int
    allocation_pct: int = 100


# ---------- Squad ----------
class SquadCreate(BaseModel):
    """Fields to create a squad. budget_enabled is intentionally not settable here
    (a tribe leader turns budget on afterwards via SquadUpdate)."""
    tribe_id: Optional[int] = None  # required for admin; tribe leaders use their own tribe
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = None
    leader_user_id: Optional[int] = None
    display_order: int = 0
    kpis_enabled: bool = True
    squad_type: SquadType = "product"
    products: list[str] = []
    hardware: list[str] = []


class SquadUpdate(BaseModel):
    """Partial edit of a squad (incl. toggling budget tracking and moving tribe)."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    leader_user_id: Optional[int] = None
    display_order: Optional[int] = None
    kpis_enabled: Optional[bool] = None
    # Co-leaders hold the same rights as the leader over this squad. Replacing the
    # list is structural, like assigning the leader: a tribe leader's call.
    co_leader_user_ids: Optional[list[int]] = None
    # Contributors do the squad's reporting. Named by the tribe leader or by the
    # squad's own leadership.
    contributor_user_ids: Optional[list[int]] = None
    budget_enabled: Optional[bool] = None
    tribe_id: Optional[int] = None
    squad_type: Optional[SquadType] = None
    products: Optional[list[str]] = None
    hardware: Optional[list[str]] = None


# Trois niveaux, pas cinq: on cherche un signal, pas une note.
Mood = Literal["good", "mixed", "bad"]


class MoodIn(BaseModel):
    """Le moral que le responsable declare pour sa squad."""
    mood: Optional[Mood] = None      # None efface la declaration
    comment: Optional[str] = None


class SquadOut(ORMModel):
    """Squad summary as returned by the API (without the heavy nested report)."""
    id: int
    tribe_id: int
    name: str
    description: Optional[str] = None
    leader_user_id: Optional[int] = None
    display_order: int
    kpis_enabled: bool
    # The Steerco platforms (in the pack) this squad is linked to, as their names:
    # the squad page shows them as a read-only link to the Steerco menu.
    steerco_platforms: list[str] = []
    budget_enabled: bool = False
    # Moral de l'equipe (good|mixed|bad), avec sa date: sans elle, un moral ancien
    # se lit comme un moral actuel.
    mood: Optional[Mood] = None
    mood_at: Optional[datetime] = None
    mood_comment: Optional[str] = None
    # Same rights as the leader over this squad, without being its named leader.
    # Fed from the ORM relationship by a validator so every endpoint returning a
    # SquadOut carries it without building the list by hand.
    co_leader_user_ids: list[int] = []
    # Who fills in the reporting beside the leadership.
    contributor_user_ids: list[int] = []
    squad_type: SquadType = "product"
    products: list[str] = []
    hardware: list[str] = []


# ---------- Budget (split entry, privileged-visible) ----------
BudgetStatus = Literal["on_track", "at_risk", "over"]


class SquadBudgetIn(BaseModel):
    """Budget figures submitted for a squad; who may set which field is role-gated
    server-side (only tribe leaders may set the total envelope)."""
    total: Optional[float] = None      # envelope - tribe leader only (ignored from a squad leader)
    spent: Optional[float] = None      # consumed to date - squad leader
    forecast: Optional[float] = None   # projected landing - squad leader
    comment: Optional[str] = None


class SquadBudgetOut(BaseModel):
    """Budget as returned, with status/percentages/overrun derived server-side."""
    total: Optional[float] = None
    spent: Optional[float] = None
    forecast: Optional[float] = None
    comment: Optional[str] = None
    status: BudgetStatus = "on_track"   # derived from forecast (else spent) vs total
    spent_pct: Optional[int] = None     # spent as % of total
    forecast_pct: Optional[int] = None  # forecast as % of total
    overrun: float = 0.0               # max(0, reference - total)
    overrun_pct: int = 0               # overrun as % of total
    updated_at: Optional[datetime] = None


# ---------- Key messages (curated success / alert / risk) ----------
KeyMessageKind = Literal["success", "alert", "risk"]


class KeyMessageCreate(BaseModel):
    """Fields to add a curated executive message (year comes from the route/context)."""
    kind: KeyMessageKind = "success"
    text: str = Field(min_length=1)
    display_order: int = 0


class KeyMessageUpdate(BaseModel):
    """Partial edit of a key message."""
    kind: Optional[KeyMessageKind] = None
    text: Optional[str] = None
    display_order: Optional[int] = None


class KeyMessageOut(ORMModel):
    """Key message as returned by the API."""
    id: int
    squad_id: int
    year: int
    kind: KeyMessageKind
    text: str
    display_order: int
    created_at: datetime
    # The submission that carried it; None while its reporting is open.
    snapshot_id: int | None = None


class LeaderInfo(BaseModel):
    """Minimal identity of a squad/tribe leader for display in cards and details."""
    id: Optional[int] = None
    display_name: Optional[str] = None
    email: Optional[str] = None


class SquadDetail(SquadOut):
    """Full squad report: SquadOut plus all nested content and computed roll-ups.

    ``budget`` is only populated for privileged viewers (squad leader, its tribe
    leader, admins); other viewers receive it as None.
    """
    leader: Optional[LeaderInfo] = None
    co_leaders: list[LeaderInfo] = []
    contributors: list[LeaderInfo] = []
    year: int
    annual_progress: int
    freshness: dict
    counts: dict
    # Combien d'engagements la squad a pris pour l'annee. La page de saisie le dit
    # dans sa liste de controle, au meme titre que les jalons ou les KPI: ce qui
    # n'est pas rappele avant d'envoyer est ce qu'on oublie de remplir.
    otd_count: int = 0
    quarter_progress: dict
    roadmap_items: list[RoadmapItemOut]
    kpis: list[KpiOut]
    members: list[MemberOut]
    key_messages: list[KeyMessageOut] = []
    committees: list[CommitteeOut] = []
    budget: Optional[SquadBudgetOut] = None   # only populated for privileged viewers


# ---------- Dashboard ----------
class SquadCard(BaseModel):
    """One squad's condensed status for the dashboard grid (progress + risk signals)."""
    squad_id: int
    name: str
    # Le moral declare par l'equipe: un signal que les compteurs ne portent pas.
    mood: Optional[Mood] = None
    mood_at: Optional[datetime] = None
    tribe_id: int
    tribe_name: Optional[str] = None
    leader: Optional[LeaderInfo] = None
    annual_progress: int
    risk_rank: int                 # derived from blocked/at-risk counts (for sorting)
    focus_quarter: Optional[int] = None
    quarter_progress: dict         # {"1": pct, ...}
    quarter_na: list[int] = []     # quarters the squad is not concerned by (N/A)
    quarter_breakdowns: dict       # {"1": {total,on_track,at_risk,blocked,done}, ...}
    blocked_count: int             # over the year
    at_risk_count: int             # over the year
    counts: dict
    members_count: int
    freshness: dict


class DashboardSummary(BaseModel):
    """Aggregate headline figures across all squads in scope."""
    squads_total: int
    blocked_jalons: int
    at_risk_jalons: int
    squads_stale: int
    avg_progress: int


class DashboardOut(BaseModel):
    """The full dashboard payload: the summary tiles plus one card per squad."""
    year: int
    current_year: int
    current_quarter: int
    summary: DashboardSummary
    cards: list[SquadCard]


# ---------- Snapshot ----------
class SnapshotOut(ORMModel):
    """A stored report snapshot including its frozen JSON payload."""
    id: int
    squad_id: int
    submitted_by_user_id: Optional[int] = None
    submitted_at: datetime
    cycle_label: str
    payload: dict


class SnapshotMeta(ORMModel):
    """Snapshot header without the heavy payload, for listing past submissions."""
    id: int
    squad_id: int
    submitted_by_user_id: Optional[int] = None
    submitted_by_name: Optional[str] = None  # who submitted, as the history shows it
    submitted_at: datetime
    cycle_label: str


class SubmitCycleIn(BaseModel):
    """Request to submit a reporting cycle, freezing the current report as a snapshot."""
    cycle_label: Optional[str] = None
    year: Optional[int] = None


# ---------- Org chart (global, editable) ----------
class OrgNodeCreate(BaseModel):
    """Fields to create a node in a tribe's editable org chart."""
    tribe_id: Optional[int] = None
    parent_id: Optional[int] = None
    title: str = Field(min_length=1)
    person_name: Optional[str] = None
    squad_id: Optional[int] = None
    display_order: int = 0


class OrgNodeUpdate(BaseModel):
    """Partial edit of an org-chart node (incl. re-parenting via parent_id)."""
    parent_id: Optional[int] = None
    title: Optional[str] = None
    person_name: Optional[str] = None
    squad_id: Optional[int] = None
    display_order: Optional[int] = None


class OrgNodeTree(BaseModel):
    """A recursive org-chart node with its children nested underneath.

    ``squad_status`` is the derived health of the linked squad (when the node
    maps to one), surfaced so the tree can colour-code squads.
    """
    id: int
    parent_id: Optional[int] = None
    title: str
    person_name: Optional[str] = None
    squad_id: Optional[int] = None
    squad_status: Optional[QuarterHealth] = None
    display_order: int
    children: list["OrgNodeTree"] = []


class TribeOrg(BaseModel):
    """A tribe's full org chart as a forest of OrgNodeTree roots."""
    tribe_id: int
    tribe_name: str
    squads_count: int
    tree: list[OrgNodeTree]


# ---------- Feed (tweet zone) ----------
FeedKind = Literal["incident", "info", "success"]
ReactionKind = Literal["like", "ack"]


class AuthorInfo(BaseModel):
    """Minimal identity of a feed post/reply author for display."""
    id: Optional[int] = None
    display_name: Optional[str] = None
    role: Optional[str] = None


class FeedPostCreate(BaseModel):
    """Body to publish a feed post (optionally scoped to a squad)."""
    content: str = Field(min_length=1, max_length=1000)
    kind: FeedKind = "info"
    squad_id: Optional[int] = None


class FeedReplyCreate(BaseModel):
    """Body to reply to a feed post."""
    content: str = Field(min_length=1, max_length=1000)


class ReactionIn(BaseModel):
    """Body to add/toggle a reaction on a feed post."""
    kind: ReactionKind = "like"


class PinIn(BaseModel):
    """Body to pin or unpin a feed post."""
    is_pinned: bool


class FeedReplyOut(BaseModel):
    """A feed reply as returned by the API."""
    id: int
    content: str
    created_at: datetime
    author: AuthorInfo


class FeedPostOut(BaseModel):
    """A feed post as returned, with replies, reaction tallies and the caller's own reactions."""
    id: int
    content: str
    kind: FeedKind
    squad_id: Optional[int] = None
    squad_name: Optional[str] = None
    is_pinned: bool
    created_at: datetime
    author: AuthorInfo
    replies: list[FeedReplyOut]
    reactions: dict           # {"like": n, "ack": n}
    my_reactions: list[str]
    # What the caller may do on this post, decided by the server (feed._moderates)
    # so the screen never offers a button that ends in a 403.
    can_delete: bool = False
    can_pin: bool = False


# ---------- Notifications & preferences ----------
class NotificationOut(ORMModel):
    """A single in-app notification as returned by the API."""
    id: int
    kind: str
    actor_name: Optional[str] = None
    excerpt: Optional[str] = None
    link: Optional[str] = None
    is_read: bool
    created_at: datetime


class NotificationsResponse(BaseModel):
    """A page of notifications plus the unread badge count."""
    unread_count: int
    items: list[NotificationOut]


class PreferencesOut(BaseModel):
    """The user's current preferences (notifications, getting-started guide)."""
    notify_tweets: bool
    notify_replies: bool
    email_notifications: bool
    hide_getting_started: bool = False


class PreferencesUpdate(BaseModel):
    """Partial update of the preferences."""
    notify_tweets: Optional[bool] = None
    notify_replies: Optional[bool] = None
    email_notifications: Optional[bool] = None
    hide_getting_started: Optional[bool] = None


class EmailExportIn(BaseModel):
    """Request to email a one-off report export to an address."""
    to: str
    year: Optional[int] = None


class AuditOut(ORMModel):
    """An audit-log entry as returned by the API.

    ``user_email`` / ``user_name`` are resolved by the router from the acting
    user, and stay None when that account has since been deleted - the trail
    outlives its authors on purpose.
    """
    id: int
    user_id: Optional[int] = None
    user_email: Optional[str] = None
    user_name: Optional[str] = None
    action: str
    entity: Optional[str] = None
    entity_id: Optional[str] = None
    timestamp: datetime
    detail: Optional[dict] = None


class AuditPage(BaseModel):
    """One page of audit entries plus the total that matched the filters.

    ``total`` counts the filtered set, not the page: the screen needs it to say
    how much it is not showing, and to know whether a next page exists.
    """
    items: list[AuditOut]
    total: int
    limit: int
    offset: int


# ---------- Review actions ----------
class SettingsOut(BaseModel):
    """Editable application settings exposed to the admin UI."""
    staleness_threshold_days: int


class SettingsUpdate(BaseModel):
    """Update of application settings (bounded to sane ranges)."""
    staleness_threshold_days: int = Field(ge=1, le=365)


# ---------- Leaves / absences ----------
from datetime import date as _date  # local alias; date types for leave ranges

LeaveStatus = Literal["pending", "approved", "rejected", "cancelled"]


class LeaveTypeOut(ORMModel):
    """A configurable absence category as returned by the API."""
    id: int
    label: str
    color: str
    display_order: int
    is_active: bool
    requires_detail: bool = False


class LeaveTypeIn(BaseModel):
    """Create/update body for an absence category (admin-managed)."""
    label: str = Field(min_length=1, max_length=80)
    color: str = Field(default="#6B7280", max_length=9)
    display_order: int = 0
    is_active: bool = True
    requires_detail: bool = False


class LeaveIn(BaseModel):
    """Body to declare an absence over a date range (half-days on the edges)."""
    type_id: int
    start_date: _date
    end_date: _date
    start_half: bool = False
    end_half: bool = False
    detail: Optional[str] = Field(default=None, max_length=200)
    comment: Optional[str] = None
    # Leaders may file on behalf of another person in their scope; omit for self.
    user_id: Optional[int] = None


class LeaveUpdate(BaseModel):
    """Partial edit of a declared absence."""
    type_id: Optional[int] = None
    start_date: Optional[_date] = None
    end_date: Optional[_date] = None
    start_half: Optional[bool] = None
    end_half: Optional[bool] = None
    detail: Optional[str] = Field(default=None, max_length=200)
    comment: Optional[str] = None


class LeaveDecisionIn(BaseModel):
    """A leader's approve/reject decision on a pending leave request."""
    action: Literal["approve", "reject"]
    comment: Optional[str] = None


class LeaveOut(BaseModel):
    """A declared absence as returned, with resolved type/label, computed day
    count and per-viewer permission flags (can_edit / can_decide). The private
    ``comment`` is null when the viewer is not allowed to see the motif."""
    id: int
    user_id: int
    user_name: str
    tribe_id: Optional[int] = None
    type_id: int
    type_label: str
    type_color: str
    type_requires_detail: bool = False
    start_date: _date
    end_date: _date
    start_half: bool
    end_half: bool
    days: float
    status: LeaveStatus
    detail: Optional[str] = None  # public clarification of the type (e.g. "Déménagement")
    comment: Optional[str] = None  # private motif; null when the viewer may not see it
    created_at: Optional[datetime] = None
    decided_by_name: Optional[str] = None
    decided_at: Optional[datetime] = None
    decision_comment: Optional[str] = None
    can_edit: bool = False
    can_decide: bool = False


class LeaveConfigOut(BaseModel):
    """A tribe's current leave policy (approval requirement + overlap threshold)."""
    tribe_id: int
    tribe_name: str
    require_approval: bool
    overlap_threshold: int


class LeaveConfigIn(BaseModel):
    """Update of a tribe's leave policy (tribe leader / admin)."""
    require_approval: Optional[bool] = None
    overlap_threshold: Optional[int] = Field(default=None, ge=1, le=99)


class LeaveOverlapDay(BaseModel):
    """A day where a squad's simultaneous absences reach/exceed the warning threshold."""
    squad_id: int
    squad_name: str
    day: _date
    count: int
    names: list[str]
