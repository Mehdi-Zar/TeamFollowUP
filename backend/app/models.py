"""SQLAlchemy ORM models - the database schema of the TeamFollowUP.

Every persisted entity lives here as a declarative model mapped onto a table.
The domain is a multi-tenant reporting tool organised around a hierarchy:

    Tribe (tenant) -> Initiative (tagged subject of the year, across squads)
                   -> RoadmapItem (jalon: one squad's deliverable) -> Otd (0..1)

An OTD is the management's commitment on one jalon's date. It weighs on the squad
leader's bonus, so it is confidential (docs/41): only its own menu shows it. Around
them: KPIs, budgets, key messages,
committees, a social feed, notifications, leaves/absences, audit log and machine
API keys. Business-rule and constraint details that aren't obvious from the
column type are documented inline next to each field.
"""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import event
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Table,
    Text,
    JSON,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC datetime.

    Used as the default/onupdate for timestamp columns so every stored time is
    unambiguously UTC (never a naive local time).
    """
    return datetime.now(timezone.utc)


# Global roles: admin | tribe_leader | squad_leader | member
class Tribe(Base):
    """A tenant: the top-level organisational unit that owns squads and users.

    Also holds tribe-wide leave/absence policy (approval requirement and the
    overlap warning threshold) configured by its tribe leader.
    """
    __tablename__ = "tribes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Leave/absence management, configurable per tribe (deps.can_manage_leave).
    # When approval is required, a member's request starts "pending" until a
    # squad/tribe leader approves it; otherwise it is recorded immediately.
    leaves_require_approval: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, server_default="true")
    # Warn leaders when this many people of one squad are absent on the same day.
    leaves_overlap_threshold: Mapped[int] = mapped_column(
        Integer, default=3, nullable=False, server_default="3")

    squads: Mapped[list["Squad"]] = relationship(back_populates="tribe")


class User(Base):
    """A login account and its role, tribe membership and notification settings.

    Identity may come from SSO (``auth_subject`` links to the IdP subject) or a
    local password (``password_hash``). ``role`` and ``status`` together decide
    what the account may do and whether it may sign in at all.
    """
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Login identifier; unique + indexed because it is the natural lookup key.
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Built-in role (admin|tribe_leader|squad_leader|member) or a custom persona key.
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="member")
    # Access lifecycle: pending (provisioned by SSO, awaiting validation) | active
    # (validated) | disabled (revoked). Only "active" accounts may use the app.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    # Tribe the user belongs to; NULL for admins (who are global / cross-tribe).
    tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id"), nullable=True, index=True)
    # A pending account: the tribe (and squad) it says it belongs to, or that an
    # administrator routed it to. Read only when the organisation does not
    # already tell (access.request_scope).
    # use_alter: squads point back to users (leader), the cycle must not decide
    # the order tables are created and dropped in.
    requested_tribe_id: Mapped[int | None] = mapped_column(
        ForeignKey("tribes.id", ondelete="SET NULL", use_alter=True, name="fk_users_requested_tribe"), nullable=True)
    requested_squad_id: Mapped[int | None] = mapped_column(
        ForeignKey("squads.id", ondelete="SET NULL", use_alter=True, name="fk_users_requested_squad"), nullable=True)
    # Stable IdP subject identifier for SSO logins (indexed for callback lookup).
    auth_subject: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    # The identity provider's own id for the account when it provisions it over
    # SCIM (Entra sends its objectId, Okta its user id): how it finds it again.
    scim_external_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    # Emergency local admin created at first boot; protected from non-admin edits.
    is_break_glass: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Argon2 hash for local (non-SSO) login; NULL for accounts that only use SSO.
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # notification preferences
    notify_tweets: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify_replies: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    subscribe_weekly_report: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Personal report subscription: send the report every N days (0 = unsubscribed).
    report_interval_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    report_last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # "Don't show at startup" for the getting-started guide. Kept on the account,
    # not in the browser: a browser that clears its storage would show it again.
    hide_getting_started: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false",
                                                       nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Moves on logout and on any password, role or status change: every session
    # token carries it ("sv"), and a token with an older version is refused.
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    # Squads this user leads (via Squad.leader_user_id); explicit FK because
    # Squad references users more than once.
    led_squads: Mapped[list["Squad"]] = relationship(back_populates="leader", foreign_keys="Squad.leader_user_id")
    # Squads this user co-leads: the same rights, without being the named leader.
    co_led_squads: Mapped[list["Squad"]] = relationship(secondary="squad_coleaders",
                                                        back_populates="co_leaders")
    # Squads whose reporting this user fills in, without leading them.
    contributed_squads: Mapped[list["Squad"]] = relationship(secondary="squad_contributors",
                                                             back_populates="contributors")


# Co-leaders of a squad. The squad keeps ONE named leader (``leader_user_id``, the
# person a report or an OTD is addressed to); co-leaders hold exactly the same rights
# over the squad without disputing that identity. Holidays, a squad piloted by two
# people, a handover in progress: all of them used to mean sharing an account or
# moving the leader field back and forth.
squad_coleaders = Table(
    "squad_coleaders",
    Base.metadata,
    Column("squad_id", ForeignKey("squads.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


# Contributors of a squad: they fill in and submit its weekly reporting, and do
# nothing else (the set-up, team, budget, committees, stays with its leadership).
squad_contributors = Table(
    "squad_contributors",
    Base.metadata,
    Column("squad_id", ForeignKey("squads.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


class Squad(Base):
    """A team inside a tribe - the main unit that reports progress.

    Carries its own reporting configuration (KPIs on/off, budget tracking on/off)
    and owns the bulk of the app's content: roadmap milestones, members, KPIs,
    budgets, etc. All of those child relationships cascade-delete so removing a
    squad cleans up its entire report.
    """
    __tablename__ = "squads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    leader_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    kpis_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Budget tracking is opt-in per squad: the tribe leader turns it on, then the
    # squad leader reports the figures. The amounts (SquadBudget) are visible only
    # to the squad leader, its tribe leader and admins.
    budget_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Product name(s) the squad owns, and optional hardware name(s). Free lists of
    # strings (set on squad create/edit, shown at the top of the squad page).
    products: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    hardware: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # Moral de l'equipe, en trois niveaux: good | mixed | bad, ou NULL tant que
    # personne ne s'est prononce. Trois niveaux et pas cinq: une echelle fine
    # invite a la nuance, et ce qu'on veut lire ici est un signal, pas une note.
    # La date sert a dire "c'est vieux": un moral de mars affiche en septembre
    # ment plus surement qu'une case vide.
    mood: Mapped[str | None] = mapped_column(String(10), nullable=True)
    mood_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mood_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    tribe: Mapped["Tribe"] = relationship(back_populates="squads")
    leader: Mapped["User | None"] = relationship(back_populates="led_squads", foreign_keys=[leader_user_id])
    # Same rights as ``leader`` over this squad (see deps.leads_this_squad), without
    # being the squad's named leader.
    co_leaders: Mapped[list["User"]] = relationship(secondary=squad_coleaders,
                                                    back_populates="co_led_squads")

    @property
    def co_leader_user_ids(self) -> list[int]:
        """The co-leaders as plain ids, read straight by the API schemas."""
        return [u.id for u in self.co_leaders]
    # Who does the reporting beside the leadership (see deps.reports_for_squad).
    contributors: Mapped[list["User"]] = relationship(secondary=squad_contributors,
                                                      back_populates="contributed_squads")

    @property
    def contributor_user_ids(self) -> list[int]:
        """The contributors as plain ids, read straight by the API schemas."""
        return [u.id for u in self.contributors]
    @property
    def steerco_platforms(self) -> list[str]:
        """Names of the Steerco platforms in the pack this squad is linked to."""
        return sorted(p.name for p in self.platforms if p.steerco_enabled)

    platforms: Mapped[list["Platform"]] = relationship(secondary="platform_contributors",
                                                       back_populates="contributors")
    roadmap_items: Mapped[list["RoadmapItem"]] = relationship(
        back_populates="squad", cascade="all, delete-orphan",
        foreign_keys="RoadmapItem.squad_id")
    quarter_progress: Mapped[list["QuarterProgress"]] = relationship(back_populates="squad", cascade="all, delete-orphan")
    kpis: Mapped[list["Kpi"]] = relationship(back_populates="squad", cascade="all, delete-orphan")
    members: Mapped[list["Member"]] = relationship(back_populates="squad", cascade="all, delete-orphan")
    snapshots: Mapped[list["ReportSnapshot"]] = relationship(back_populates="squad", cascade="all, delete-orphan")
    budgets: Mapped[list["SquadBudget"]] = relationship(back_populates="squad", cascade="all, delete-orphan")
    key_messages: Mapped[list["KeyMessage"]] = relationship(back_populates="squad", cascade="all, delete-orphan")
    committees: Mapped[list["Committee"]] = relationship(back_populates="squad", cascade="all, delete-orphan")
    # The OTDs held on this squad's jalons, and the frozen ones (docs/41). The
    # database cascades the delete (ON DELETE CASCADE), hence passive_deletes.
    otds: Mapped[list["Otd"]] = relationship(back_populates="squad", passive_deletes=True,
                                             foreign_keys="Otd.squad_id")


class Member(Base):
    """A person in a squad (org chart). Optionally linked to a login account."""
    __tablename__ = "members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The key to the login account (lowercase): the link below is made from it, at
    # once or when the account appears (see memberlink).
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Share of the person's time spent on this squad (100 = full time).
    allocation_pct: Mapped[int] = mapped_column(Integer, default=100, server_default="100", nullable=False)

    squad: Mapped["Squad"] = relationship(back_populates="members")
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])


class OrgNode(Base):
    """Editable global tribe org chart (hybrid: a node may link to a squad)."""
    __tablename__ = "org_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id"), nullable=False, index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("org_nodes.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    person_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    squad_id: Mapped[int | None] = mapped_column(ForeignKey("squads.id"), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # The linked squad, read for its current name (loaded with the node).
    squad: Mapped["Squad | None"] = relationship(foreign_keys=[squad_id], lazy="selectin")


class Initiative(Base):
    """The big subject of the year for a tribe, carried by jalons of any of its squads.

    Its short ``tag`` (unique in the tribe and the year, "BROMO") names the lane of
    the roadmap; every jalon belongs to exactly one initiative. Created by the
    tribe leader, or on the fly from a jalon by anyone who reports; renamed,
    merged and carried over to the next year by the tribe leader (docs/41).
    """
    __tablename__ = "initiatives"
    __table_args__ = (UniqueConstraint("tribe_id", "year", "tag", name="uq_initiative_tag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tag: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Set by the data migration (a provisional tag, a former milestone theme) until
    # the tribe leader has looked at it: the Initiatives page lists them.
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false",
                                               nullable=False)
    # The initiative of the previous year this one carries on (one click, docs/41).
    carried_from_id: Mapped[int | None] = mapped_column(
        ForeignKey("initiatives.id", ondelete="SET NULL"), nullable=True, index=True)

    jalons: Mapped[list["RoadmapItem"]] = relationship(back_populates="initiative",
                                                       foreign_keys="RoadmapItem.initiative_id")


class Otd(Base):
    """An On-Time Delivery commitment: the management commits on the date of ONE
    jalon (docs/41). Set by the tribe leader (or an admin); the squad's leadership
    declares the delivery. Its status is derived from the jalon and the date.

    It weighs on the squad leader's bonus, so it is confidential: only the OTD menu
    shows it, to the squad's leader and co-leaders, the tribe leader and the admin.

    ``frozen`` OTDs are those of the former model (an OTD grouping several jalons,
    or taken by the squad itself), kept as they stood on the day of the migration:
    ``frozen_snapshot`` holds their jalons and status, nothing recomputes them, and
    only a delivery can still be declared on them.
    """
    __tablename__ = "otds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # The squad whose leadership sees the OTD: the jalon's squad, kept here so the
    # frozen OTDs (with no jalon) have one too. NULL only for a frozen OTD that no
    # squad held: the tribe leader alone sees it.
    squad_id: Mapped[int | None] = mapped_column(
        ForeignKey("squads.id", ondelete="CASCADE"), nullable=True, index=True)
    # The jalon committed on. One OTD per jalon; NULL only for a frozen OTD.
    roadmap_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("roadmap_items.id", ondelete="CASCADE"), nullable=True, unique=True, index=True)
    # A frozen OTD keeps its own title; a new one is named by its jalon.
    title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    budget_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    committed_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The first committed date, kept when the date is moved: the OTD is judged on
    # the current date, and the shift stays visible.
    initial_committed_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # A status declared by hand (delivered | delivered_late | not_delivered). It wins
    # over the computed (or frozen) status as long as it exists.
    declared_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    declared_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    declared_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Cancelled (dropped or descoped): still shown, dated, out of every count.
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    frozen: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    frozen_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 server_default=func.now(), nullable=False)

    jalon: Mapped["RoadmapItem | None"] = relationship(back_populates="otd",
                                                       foreign_keys=[roadmap_item_id])
    squad: Mapped["Squad | None"] = relationship(back_populates="otds", foreign_keys=[squad_id])

    @property
    def label(self) -> str:
        """What the OTD is called: its own title when frozen, its jalon's otherwise."""
        if self.title:
            return self.title
        return self.jalon.title if self.jalon is not None else ""




class RoadmapItem(Base):
    """A roadmap milestone ("jalon") planned in a given year/quarter for a squad.

    The most detailed reporting unit: a deliverable of one initiative, planned in a
    quarter (and a month when known). It may carry one OTD (the management's
    commitment on its date) and declare dependencies on other squads or tribes
    (or free text). ``status`` drives the at-risk/blocked signals of the dashboard.
    """
    __tablename__ = "roadmap_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    quarter: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..4
    # The month, when known (1..12, inside the quarter): the deck's "03/2027".
    month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    # EA|GA for a product release; NP (not a product release: a security
    # committee, an audit) and OT (other, named below) are drawn without a tag.
    release_stage: Mapped[str] = mapped_column(String(2), nullable=False, default="EA")
    release_stage_other: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # What the jalon is (docs/42): 'tech' (a prerequisite other jalons wait on) or
    # 'func' (value a user sees). NULL on jalons written before 5.2: "to qualify".
    nature: Mapped[str | None] = mapped_column(String(4), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    success_criteria: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_benefit: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Free-text dependency note (kept for the "text" kind and as a fallback label).
    dependencies: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Structured dependency: a dependency can target a squad, a tribe, or be free text.
    dependency_kind: Mapped[str | None] = mapped_column(String(10), nullable=True)  # text|squad|tribe
    dependency_squad_id: Mapped[int | None] = mapped_column(ForeignKey("squads.id", ondelete="SET NULL", name="fk_roadmap_dep_squad"), nullable=True)
    dependency_tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id", ondelete="SET NULL", name="fk_roadmap_dep_tribe"), nullable=True)
    risks: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="on_track")  # not_started|on_track|at_risk|blocked|done
    # When the milestone was last marked done (set by a listener on ``status``):
    # an OTD finished after its date is "delivered late", not "delivered".
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # The initiative this jalon delivers for: mandatory, same tribe and year.
    initiative_id: Mapped[int] = mapped_column(
        ForeignKey("initiatives.id", ondelete="RESTRICT"), nullable=False, index=True)

    squad: Mapped["Squad"] = relationship(back_populates="roadmap_items", foreign_keys=[squad_id])
    dependency_squad: Mapped["Squad | None"] = relationship(foreign_keys=[dependency_squad_id])
    dependency_tribe: Mapped["Tribe | None"] = relationship(foreign_keys=[dependency_tribe_id])
    initiative: Mapped["Initiative"] = relationship(back_populates="jalons",
                                                    foreign_keys=[initiative_id])
    otd: Mapped["Otd | None"] = relationship(back_populates="jalon", uselist=False,
                                             foreign_keys="Otd.roadmap_item_id",
                                             passive_deletes=True)

    # Every dependency of the milestone (several squads, several tribes, free
    # text), in the order they were given. The dependency_* columns above keep the
    # first one, for the frozen submissions and the older API that read only one.
    deps: Mapped[list["RoadmapDependency"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", order_by="RoadmapDependency.position",
        foreign_keys="RoadmapDependency.item_id")

    def dependency_to_text(self, label: str) -> None:
        """Turn a squad or tribe dependency into free text under ``label``, for
        when the target is deleted: the milestone still depends on that work, the
        link just cannot outlive the row it points to."""
        self.dependency_kind = "text"
        self.dependencies = self.dependencies or label
        self.dependency_squad_id = None
        self.dependency_tribe_id = None


class RoadmapDependency(Base):
    """One dependency of a milestone: another squad, a tribe, another jalon
    (docs/42), or something outside the app (free text). A milestone can wait on
    several of each."""
    __tablename__ = "roadmap_dependencies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("roadmap_items.id", ondelete="CASCADE"),
                                         nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # squad|tribe|jalon|text
    squad_id: Mapped[int | None] = mapped_column(ForeignKey("squads.id", ondelete="SET NULL"),
                                                 nullable=True, index=True)
    tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id", ondelete="SET NULL"),
                                                 nullable=True, index=True)
    text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # The jalon waited on (kind 'jalon'). Turned into text before that jalon is
    # deleted (roadmap.delete_item); SET NULL is only the safety net.
    jalon_id: Mapped[int | None] = mapped_column(
        ForeignKey("roadmap_items.id", ondelete="SET NULL", name="fk_roadmap_dep_jalon"),
        nullable=True, index=True)

    item: Mapped["RoadmapItem"] = relationship(back_populates="deps", foreign_keys=[item_id])
    jalon: Mapped["RoadmapItem | None"] = relationship(foreign_keys=[jalon_id])
    squad: Mapped["Squad | None"] = relationship(foreign_keys=[squad_id])
    tribe: Mapped["Tribe | None"] = relationship(foreign_keys=[tribe_id])


class QuarterProgress(Base):
    """What a squad says about one quarter of its year: only that it is not
    concerned by it (it started later in the year), shown as N/A and never as 0 %.
    The percentage itself is derived from the jalons (status.year_progress);
    ``progress_pct`` is a former hand-typed figure nothing reads any more.

    Unique per (squad, year, quarter).
    """
    __tablename__ = "quarter_progress"
    __table_args__ = (UniqueConstraint("squad_id", "year", "quarter", name="uq_quarter_progress"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    quarter: Mapped[int] = mapped_column(Integer, nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The squad is not concerned by this quarter (it started later in the year):
    # shown as N/A, never as 0 %. Only a quarter without jalons can say so.
    not_applicable: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)

    squad: Mapped["Squad"] = relationship(back_populates="quarter_progress")


class SquadBudget(Base):
    """Per-squad, per-year budget envelope. The tribe leader enables budget on the
    squad (Squad.budget_enabled); the squad leader reports `total` (allocated) and
    `spent` (consumed/forecast). On-track and overrun are derived from those two.
    Restricted to the squad leader, its tribe leader and admins."""
    __tablename__ = "squad_budgets"
    __table_args__ = (UniqueConstraint("squad_id", "year", name="uq_squad_budget"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)      # envelope, set by tribe leader
    spent: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)      # consumed to date, by squad leader
    forecast: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)   # projected landing, by squad leader
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow,
                                                 nullable=False)

    squad: Mapped["Squad"] = relationship(back_populates="budgets")


# A squad says at most this many key messages per reporting: what a reader takes
# in at a glance, and what the export slide can hold.
KEY_MESSAGES_MAX = 4


def stage_tag(code: str | None) -> str | None:
    """The tag a jalon's stage draws: EA or GA. A jalon outside a product release
    (NP) or of another kind (OT) has none."""
    return code if code in ("EA", "GA") else None


class KeyMessage(Base):
    """A hand-curated executive message for a squad/year: a success, an alert or a
    risk. Surfaced on the squad page below the roadmap to give a narrative readout."""
    __tablename__ = "key_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="success")  # success|alert|risk
    text: Mapped[str] = mapped_column(Text, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # The submission that carried the message; NULL while its reporting is open.
    # No foreign key: a data reset empties the snapshots before the messages.
    snapshot_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    squad: Mapped["Squad"] = relationship(back_populates="key_messages")


def current_key_messages(messages, year: int) -> list["KeyMessage"]:
    """The key messages a document shows for a squad and year: those of the
    reporting in progress (the submitted ones are carried over into it, see
    ``carry_over_key_messages``, so it never starts empty by accident)."""
    picked = [m for m in messages if m.year == year and m.snapshot_id is None]
    return sorted(picked, key=lambda x: (x.display_order, x.id))


def carry_over_key_messages(db, squad_id: int, year: int, snapshot_id: int) -> None:
    """Close the open key messages of a squad and year on a submission, then copy
    them, open again, into the next reporting.

    The closed rows stay as they were sent (the submission's history); the copies
    are what the squad edits or deletes next time. Without them the squad found
    its messages read only after a submission, and the first one it added made
    all the others disappear."""
    open_ = (db.query(KeyMessage)
             .filter(KeyMessage.squad_id == squad_id, KeyMessage.year == year,
                     KeyMessage.snapshot_id.is_(None))
             .order_by(KeyMessage.display_order, KeyMessage.id).all())
    for m in open_:
        m.snapshot_id = snapshot_id
        db.add(KeyMessage(squad_id=m.squad_id, year=m.year, kind=m.kind, text=m.text,
                          display_order=m.display_order, created_at=m.created_at,
                          created_by_user_id=m.created_by_user_id))
    db.flush()


class Committee(Base):
    """A recurring governance meeting ("comitologie") a squad runs: its name,
    purpose, cadence and logistics. Declared by the squad leader, read by the
    tribe leader for oversight. Standing (not year-scoped)."""
    __tablename__ = "committees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    # daily | weekly | biweekly | per_sprint | monthly | quarterly | yearly | on_demand | other
    frequency: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    # Free-text cadence when frequency == "other".
    frequency_other: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # For recurring cadences: mon..sun (nullable). Free scheduling detail otherwise.
    day_of_week: Mapped[str | None] = mapped_column(String(16), nullable=True)
    time_of_day: Mapped[str | None] = mapped_column(String(5), nullable=True)   # "HH:MM"
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    participants: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    squad: Mapped["Squad"] = relationship(back_populates="committees")


class Kpi(Base):
    """A key performance indicator tracked by a squad (target vs current value).

    Only shown when the squad has KPIs enabled. ``trend_status`` summarises how
    the current value tracks against the target.
    """
    __tablename__ = "kpis"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    target_value: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    current_value: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    trend_status: Mapped[str] = mapped_column(String(20), nullable=False, default="on_target")
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    squad: Mapped["Squad"] = relationship(back_populates="kpis")


class ReportSnapshot(Base):
    """An immutable point-in-time capture of a squad's full report at submission.

    Taken when a squad submits a reporting cycle: the whole computed report is
    frozen into ``payload`` (JSON) so it can be re-read later exactly as it was,
    independent of subsequent edits. ``cycle_label`` names the cycle.
    """
    __tablename__ = "report_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id"), nullable=False, index=True)
    submitted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    # Frozen copy of the entire report at submission time (self-contained JSON).
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    cycle_label: Mapped[str] = mapped_column(String(100), nullable=False)

    squad: Mapped["Squad"] = relationship(back_populates="snapshots")


class FeedPost(Base):
    """A short message in the social feed ("tweet zone"): incident, info or success.

    Can be tribe-wide or scoped to a squad, and pinned to stay at the top. Owns
    its replies and reactions, which cascade-delete with the post.
    """
    __tablename__ = "feed_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id"), nullable=True, index=True)
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    content: Mapped[str] = mapped_column(String(1000), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="info")  # incident|info|success
    squad_id: Mapped[int | None] = mapped_column(ForeignKey("squads.id"), nullable=True)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    author: Mapped["User | None"] = relationship(foreign_keys=[author_user_id])
    replies: Mapped[list["FeedReply"]] = relationship(back_populates="post", cascade="all, delete-orphan")
    reactions: Mapped[list["FeedReaction"]] = relationship(back_populates="post", cascade="all, delete-orphan")


class FeedReply(Base):
    """A comment on a FeedPost."""
    __tablename__ = "feed_replies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("feed_posts.id"), nullable=False, index=True)
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    content: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    post: Mapped["FeedPost"] = relationship(back_populates="replies")
    author: Mapped["User | None"] = relationship(foreign_keys=[author_user_id])


class FeedReaction(Base):
    """A user's reaction (like / ack) to a FeedPost.

    Unique per (post, user, kind) so each user registers a given reaction on a
    post at most once.
    """
    __tablename__ = "feed_reactions"
    __table_args__ = (UniqueConstraint("post_id", "user_id", "kind", name="uq_feed_reaction"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("feed_posts.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="like")  # like|ack

    post: Mapped["FeedPost"] = relationship(back_populates="reactions")


class Notification(Base):
    """A per-user in-app notification (e.g. a new tweet or reply mentioning them).

    Denormalises the actor name / excerpt / link so the notification renders
    without re-joining the source entity, which may later change or be deleted.
    """
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)  # tweet | reply
    actor_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(String(300), nullable=True)
    link: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ReportSubscription(Base):
    """A user's email subscription to a report, on their own cadence.

    squad_id NULL = the dashboard report scoped to the user's visibility
    (global for admins, their tribe otherwise). squad_id set = that squad only.
    """
    __tablename__ = "report_subscriptions"
    __table_args__ = (UniqueConstraint("user_id", "squad_id", name="uq_report_sub_user_squad"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    squad_id: Mapped[int | None] = mapped_column(ForeignKey("squads.id"), nullable=True, index=True)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # legacy cadence
    # Preferred schedule: send on these weekdays (0=Mon..6=Sun) at this hour (UTC).
    weekdays: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    hour: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    """A single runtime-editable setting, stored as a key/value string pair.

    Generic bag for admin-tunable values that must survive restarts and be
    changed without a redeploy (unlike the static, env-driven :mod:`.config`).
    The key is the primary key.
    """
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class ReportBaseline(Base):
    """Snapshot of a report's state at the last time it was emailed, keyed by
    scope ("global", "tribe:<id>", "sub:<id>"). Diffed against the next send to
    tell each recipient what changed since their previous report."""
    __tablename__ = "report_baselines"

    scope_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    signature: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ReportSend(Base):
    """One send of a scheduled report diffusion (reportconfig): when, how it was
    triggered (``schedule``, ``now``, ``test``), how many mails went out and which
    were refused. The diffusion screen shows the latest ones as its history. No
    foreign key: a diffusion lives in ``app_settings``, and its history goes with
    it (reportconfig.delete_diffusion)."""
    __tablename__ = "report_sends"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    diffusion_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False)
    sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recipients: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[list | None] = mapped_column(JSON, nullable=True)
    missing: Mapped[list | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class LeaveType(Base):
    """A configurable category of absence (Congés payés, RTT, Maladie, …).

    Managed by admins (Admin → Congés). The `color` drives the pill colour in the
    team calendar; deactivating a type hides it from new declarations while keeping
    existing leaves valid."""
    __tablename__ = "leave_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    color: Mapped[str] = mapped_column(String(9), nullable=False, default="#6B7280")
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # When true, declaring this type prompts the user for a short free-text detail
    # (e.g. the "Autre"/"Other" type → "specify what"). Stored on Leave.detail.
    requires_detail: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default="false")


class Leave(Base):
    """A declared absence for one person over a date range.

    Attached to a login account (User). The *type* is visible to everyone in the
    person's tribe (admins see all); the free-text *comment* (motif) is visible
    only to the person, their squad/tribe leader and admins. Half-days are encoded
    on the range edges (start_half = starts in the afternoon, end_half = ends at
    noon)."""
    __tablename__ = "leaves"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    # Denormalised at creation so visibility queries stay tribe-scoped even if the
    # user later moves tribe (the leave keeps the tribe it was filed under).
    tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id"), nullable=True, index=True)
    type_id: Mapped[int] = mapped_column(ForeignKey("leave_types.id"), nullable=False, index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_half: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # PM only on first day
    end_half: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)    # AM only on last day
    # Short clarification of the type (used when the type requires_detail, e.g.
    # "Autre" → "Déménagement"). Public, like the type label.
    detail: Mapped[str | None] = mapped_column(String(200), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)  # private motif
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending|approved|rejected|cancelled
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    type: Mapped["LeaveType"] = relationship(foreign_keys=[type_id])


class RemotePattern(Base):
    """The usual remote work week of one person (ADR 0021, app/presence.py).

    ``weekdays`` lists the weekdays (0 = Monday .. 4 = Friday) the person usually
    works remotely. No row means always on site. Remote work is not an absence:
    it is kept apart from the leaves and needs no approval."""
    __tablename__ = "remote_patterns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         nullable=False, unique=True, index=True)
    weekdays: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)


class RemoteDay(Base):
    """A change to the usual week for one day: remote on a usual on-site day, or
    on site on a usual remote day (ADR 0021). Full days only."""
    __tablename__ = "remote_days"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_remote_day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         nullable=False, index=True)
    day: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    location: Mapped[str] = mapped_column(String(8), nullable=False)  # remote | onsite
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)


class AuditLog(Base):
    """An append-only record of a security-relevant action for traceability.

    Captures who did what to which entity and when, with optional structured
    ``detail``. ``user_id`` stays nullable so the trail survives deletion of the
    acting user. Retention is governed by ``audit_retention_days`` in config.
    """
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ApiKey(Base):
    """A machine credential for the read-only API (Admin → API).

    Not a user: a key is a service credential owned by the organisation, so it
    survives the departure of whoever created it. The secret is shown once at
    creation and only its argon2 hash is stored - `prefix` is the non-secret
    handle used to display and look the key up.

    Scope of what it may read is the intersection of:
      * `scopes`   - which resources (see app/apikeys.py SCOPES);
      * `tribe_id` - which tribe (NULL = every tribe).
    """
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Public, non-secret handle: the "trt_ab12cd34" head of the key.
    prefix: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    key_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    scopes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # NULL = all tribes; otherwise the key only ever sees that tribe.
    tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id"), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    tribe: Mapped["Tribe | None"] = relationship(foreign_keys=[tribe_id])
    created_by: Mapped["User | None"] = relationship(foreign_keys=[created_by_user_id])


# Which squads feed a platform. A squad may serve several platforms (Managed
# Services contributes to more than one), hence a link table rather than a column
# on either side.
platform_contributors = Table(
    "platform_contributors",
    Base.metadata,
    Column("platform_id", ForeignKey("platforms.id", ondelete="CASCADE"), primary_key=True),
    Column("squad_id", ForeignKey("squads.id", ondelete="CASCADE"), primary_key=True),
)


class Platform(Base):
    """A platform: what the steering committee actually looks at, one slide each.

    The platform owns the **shape** of its slide (``template``): which KPI cards
    (and their sub-metrics), which SLA columns. Since 4.0 (ADR 0018) the figures are
    entered by the tribe's Steerco leaders only, so the template no longer names an
    owner per item. The linked squads (``contributors``, shown as "squads
    concerned") are optional: they feed "take over from the reporting" with their
    key messages and give the squad page its link to the platform.

    ``template`` shape (see app/platforms.py, which is the authority on it):
        {"kpis": [{"label": "K8aaS", "sub": ["GitLab", ...]}],
         "sla":  [{"label": "Gitlab"}],
         "display": {"kpi_chart": "auto", "chart_kpis": []}}
    """
    __tablename__ = "platforms"
    __table_args__ = (UniqueConstraint("tribe_id", "name", name="uq_platform_tribe_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id", ondelete="CASCADE"),
                                          nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Off means the platform keeps its data but produces no slide in the pack.
    steerco_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    template: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    tribe: Mapped["Tribe"] = relationship()
    contributors: Mapped[list["Squad"]] = relationship(secondary=platform_contributors,
                                                       back_populates="platforms")
    entries: Mapped[list["SteercoEntry"]] = relationship(back_populates="platform",
                                                         cascade="all, delete-orphan")
    # The people who fill in this platform's figures (ADR 0019), besides the Steerco leaders.
    steerco_contributors: Mapped[list["SteercoContributor"]] = relationship(
        back_populates="platform", cascade="all, delete-orphan")


class SteercoEntry(Base):
    """One platform's Steering-Committee (steerco) monthly snapshot.

    A platform has at most one entry per month (unique constraint): the row is the
    slide's figures for that month, entered by the tribe's Steerco leaders. The
    one-pager (HTML / PPTX) is not stored: it is rebuilt on the fly from the year's
    rows, so the charts and the annual SLA row stay in sync by construction.

    The snapshot fields live in the schemaless ``data`` JSON blob rather than in
    columns, so the input shape can evolve without a migration per field. See
    ``app/routers/steerco.py`` and ``frontend/src/steerco.ts`` for that shape, which
    is positional: ``data["kpis"][i]`` holds the value of ``template["kpis"][i]``.
    """
    __tablename__ = "steerco_entries"
    __table_args__ = (UniqueConstraint("platform_id", "period", name="uq_steerco_platform_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("platforms.id", ondelete="CASCADE"),
                                             index=True, nullable=False)
    # Reporting month, "YYYY-MM".
    period: Mapped[str] = mapped_column(String(32), nullable=False)
    # The month's snapshot: {"kpis": [...], "sla": {...}, "incidents": "13",
    # "last_events": [...], "next_events": [...]}.
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 default=utcnow, onupdate=utcnow)
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # Life cycle of the month (ADR 0018): "draft" is freely edited; "validated" is
    # read-only, what the committee saw. Reopening needs a reason (audited) and
    # stamps ``revised_at``, which the exported document then mentions.
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    # Bumped on every write: a save sent against an older version is refused (409)
    # rather than silently replacing what another Steerco leader just entered.
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    platform: Mapped["Platform"] = relationship(back_populates="entries")
    updated_by: Mapped["User | None"] = relationship(foreign_keys=[updated_by_user_id])
    validated_by: Mapped["User | None"] = relationship(foreign_keys=[validated_by_user_id])


class SteercoLeader(Base):
    """Who runs a tribe's Steerco (ADR 0018): a designation, not a persona.

    It adds to whatever role the person has (a squad leader can be one), and one
    person can hold it on several tribes, one row each. The tribe leader holds it
    on their tribe **by default**, without a row: ``excluded`` rows exist only to
    take it away from a tribe leader, which only the administrator may do.
    """
    __tablename__ = "steerco_leaders"
    __table_args__ = (UniqueConstraint("user_id", "tribe_id", name="uq_steerco_leader"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         nullable=False, index=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id", ondelete="CASCADE"),
                                          nullable=False, index=True)
    excluded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)

    user: Mapped["User"] = relationship(foreign_keys=[user_id])


class SteercoContributor(Base):
    """Who fills in one platform's figures without running the Steerco (ADR 0019).

    A Steerco leader names them, platform by platform: they enter the month (on
    screen or from Excel) of the platforms they hold, and get the monthly reminder
    for those. They do not validate, reopen, send, nor see the other platforms or the
    settings: the month the committee sees is still validated by a Steerco leader.
    """
    __tablename__ = "steerco_contributors"
    __table_args__ = (UniqueConstraint("user_id", "platform_id", name="uq_steerco_contributor"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         nullable=False, index=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("platforms.id", ondelete="CASCADE"),
                                             nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    platform: Mapped["Platform"] = relationship(back_populates="steerco_contributors")


class CsLeader(Base):
    """Who runs a tribe's Customer Success projects (ADR 0020): a designation.

    Same shape as :class:`SteercoLeader`: the tribe leader holds it by default,
    without a row, and an ``excluded`` row (set by the administrator) takes it away.
    """
    __tablename__ = "cs_leaders"
    __table_args__ = (UniqueConstraint("user_id", "tribe_id", name="uq_cs_leader"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         nullable=False, index=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id", ondelete="CASCADE"),
                                          nullable=False, index=True)
    excluded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # leader: runs Customer Success in the tribe. editor: a CS contributor, who
    # creates, updates and deletes every project of the tribe, without the
    # settings or the designations (app/csaccess.py).
    kind: Mapped[str] = mapped_column(String(16), default="leader", server_default="leader", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)

    user: Mapped["User"] = relationship(foreign_keys=[user_id])


class CsProject(Base):
    """A project the Customer Success team delivers (docs/37).

    Projects are flat: the client and the people are free text, so that
    entering one is as quick as a OneNote page. ``stage`` is a key of the tribe's
    stage list (app/csconfig.py); the blocker, the next action and the last contact
    are never stored, they are read from the items and the journal.

    ``links``: [{"label", "url"}].
    """
    __tablename__ = "cs_projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tribe_id: Mapped[int] = mapped_column(ForeignKey("tribes.id", ondelete="CASCADE"),
                                          nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    client: Mapped[str | None] = mapped_column(String(255), nullable=True)
    requesters: Mapped[str | None] = mapped_column(String(500), nullable=True)
    stage: Mapped[str] = mapped_column(String(40), nullable=False, default="request")
    # green | amber | red, set by hand; None until someone gives one.
    health: Mapped[str | None] = mapped_column(String(10), nullable=True)
    planned_delivery: Mapped[date | None] = mapped_column(Date, nullable=True)
    actual_delivery: Mapped[date | None] = mapped_column(Date, nullable=True)
    build_amount: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    # Where the billing of build_amount stands: todo (to invoice) | invoiced | paid.
    billing: Mapped[str] = mapped_column(String(20), default="todo", server_default="todo", nullable=False)
    # A discount on build_amount: a percentage (pct) or euros excl. VAT (amount).
    # The net price is computed (CsProject.net_amount), never stored.
    discount_value: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    discount_kind: Mapped[str] = mapped_column(String(10), default="pct", server_default="pct", nullable=False)

    @property
    def net_amount(self):
        """The price after the discount, never below zero. None without a price."""
        from decimal import Decimal
        if self.build_amount is None:
            return None
        price = Decimal(str(self.build_amount))
        d = Decimal(str(self.discount_value or 0))
        off = price * d / 100 if self.discount_kind == "pct" else d
        return max(Decimal("0"), price - off).quantize(Decimal("0.01"))
    cost_code: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # What the project costs the team (app/csfinance.py): days planned and spent,
    # valued at the tribe's internal day rate, plus the external expenses.
    days_estimated: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    days_spent: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    # uncapped | capped; the cap itself is free text (an amount, a quota).
    links: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)
    # An identity that survives an export and an import (ADR 0022): a project
    # restored from a backup file replaces itself instead of coming back twice.
    uid: Mapped[str] = mapped_column(String(36), nullable=False, unique=True, index=True,
                                     default=lambda: str(uuid.uuid4()))
    # The bin: a deleted project keeps everything for csbackup.TRASH_DAYS, then
    # the scheduler purges it. Every screen and export leaves it out meanwhile.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)

    journal: Mapped[list["CsJournalEntry"]] = relationship(
        back_populates="project", cascade="all, delete-orphan",
        order_by="(CsJournalEntry.entry_date.desc(), CsJournalEntry.id.desc())")
    items: Mapped[list["CsItem"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="CsItem.id")
    contributors: Mapped[list["CsContributor"]] = relationship(
        back_populates="project", cascade="all, delete-orphan")
    billing_lines: Mapped[list["CsBillingLine"]] = relationship(
        back_populates="project", cascade="all, delete-orphan",
        order_by="(CsBillingLine.planned_on.is_(None), CsBillingLine.planned_on, CsBillingLine.id)")
    expenses: Mapped[list["CsExpense"]] = relationship(
        back_populates="project", cascade="all, delete-orphan",
        order_by="(CsExpense.spent_on.desc(), CsExpense.id.desc())")


class CsBillingLine(Base):
    """One instalment of a project's billing schedule (app/csfinance.py, docs/37).

    ``kind``: build (a share of the project's price) or run (a recurring monthly
    amount). ``status``: todo (to invoice), invoiced, paid; ``invoiced_on`` and
    ``paid_on`` say when. Internal clients: amounts excl. VAT, no tax.
    """
    __tablename__ = "cs_billing_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("cs_projects.id", ondelete="CASCADE"),
                                            nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="build")
    label: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    planned_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="todo")
    invoiced_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    invoice_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped["CsProject"] = relationship(back_populates="billing_lines")


class CsExpense(Base):
    """An external expense of a project: a licence, a subcontractor, hardware."""
    __tablename__ = "cs_expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("cs_projects.id", ondelete="CASCADE"),
                                            nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    spent_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped["CsProject"] = relationship(back_populates="expenses")


class CsContributor(Base):
    """Who fills in one Customer Success project without running the topic."""
    __tablename__ = "cs_contributors"
    __table_args__ = (UniqueConstraint("user_id", "project_id", name="uq_cs_contributor"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"),
                                         nullable=False, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("cs_projects.id", ondelete="CASCADE"),
                                            nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    project: Mapped["CsProject"] = relationship(back_populates="contributors")


class CsJournalEntry(Base):
    """One dated event of a project: a request, a decision, a proposal, a reminder.

    ``entry_date`` is typed by hand (a past date rebuilds the history); ``in_recap``
    says whether the recap mail shows it. ``people`` is free text.
    """
    __tablename__ = "cs_journal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("cs_projects.id", ondelete="CASCADE"),
                                            nullable=False, index=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="note")
    people: Mapped[str | None] = mapped_column(String(500), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    links: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    in_recap: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"),
                                                           nullable=True)

    project: Mapped["CsProject"] = relationship(back_populates="journal")


class CsItem(Base):
    """A point to follow on a project: an action, a risk, a blocker or a note.

    An open blocker makes the project read "Blocked"; the open action due first is
    its next action. Nothing else (no impact, no probability): kept simple on purpose.
    """
    __tablename__ = "cs_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("cs_projects.id", ondelete="CASCADE"),
                                            nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="action")
    label: Mapped[str] = mapped_column(String(500), nullable=False)
    owner: Mapped[str | None] = mapped_column(String(255), nullable=True)
    due: Mapped[date | None] = mapped_column(Date, nullable=True)
    opened_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    done_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped["CsProject"] = relationship(back_populates="items")


class DataSnapshot(Base):
    """A point-in-time copy of the business data, taken from the admin screen.

    The rows of every table a reset can erase, serialized to JSON and gzipped into
    ``payload``. Stored in the database rather than on a volume so it follows the
    pg_dump backups and survives a container rebuild, which is the whole point of
    taking one before an import or a reset.

    ``kind`` separates what the scheduler took (``auto``, pruned by retention) from
    what somebody took on purpose (``manual``, never pruned). See app/snapshots.py.
    """
    __tablename__ = "data_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 nullable=False, index=True)
    # The author is kept for the listing, and detached (not deleted) when their
    # account goes: a snapshot outliving its author is still worth restoring.
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # {table: row count} so the listing can say what is inside without unzipping it.
    row_counts: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    payload: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    created_by: Mapped["User | None"] = relationship(foreign_keys=[created_by_user_id])


# --------------------------------------------------------------------------
# Studio des exports (docs/35): themes, files, templates, assignments
# --------------------------------------------------------------------------
class ExportAsset(Base):
    """A file a template uses: a PowerPoint master (``pptx``), an image for a cover
    or a free layout, or a PowerPoint whose slide a template imports. Owned by the
    organisation (``tribe_id`` null) or by one tribe."""
    __tablename__ = "export_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)          # pptx | image
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id", ondelete="CASCADE"),
                                                 nullable=True, index=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExportTheme(Base):
    """How documents look, apart from what they say: a master from the asset
    library, colours that replace the renderers' own, a font and its scale.
    ``config`` = {"palette": {key: "#rrggbb"}, "font": str|None, "font_scale": float}."""
    __tablename__ = "export_themes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    master_asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("export_assets.id", ondelete="SET NULL"), nullable=True)
    tribe_id: Mapped[int | None] = mapped_column(ForeignKey("tribes.id", ondelete="CASCADE"),
                                                 nullable=True, index=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExportTemplate(Base):
    """A document template of the Studio, for one kind of document.

    ``scope_type``/``scope_id`` say whose it is (global, a tribe, a squad, a
    platform). ``mode``: ``root`` holds a full specification, ``derived`` holds
    only its differences with ``parent_id`` (and follows it), ``detached`` is a
    full copy that no longer follows anyone. ``draft`` is what the editor saves;
    ``published_version_id`` is what the exports use. ``system`` marks the shipped
    Standard templates, which cannot be edited or deleted."""
    __tablename__ = "export_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(10), nullable=False, default="global")
    scope_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("export_templates.id", ondelete="SET NULL"),
                                                  nullable=True)
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="root")
    system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    draft: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    draft_locks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    published_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    versions: Mapped[list["ExportTemplateVersion"]] = relationship(
        back_populates="template", cascade="all, delete-orphan",
        order_by="ExportTemplateVersion.number")


class ExportTemplateVersion(Base):
    """A published state of a template: what the exports used from then on. Kept to
    compare two versions and to restore an earlier one."""
    __tablename__ = "export_template_versions"
    __table_args__ = (UniqueConstraint("template_id", "number", name="uq_export_template_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("export_templates.id", ondelete="CASCADE"),
                                             nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    spec: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    locks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    comment: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    template: Mapped["ExportTemplate"] = relationship(back_populates="versions")


class ExportAssignment(Base):
    """Which template a scope uses for a kind of document. ``scope_key`` is
    ``global``, ``tribe:<id>``, ``squad:<id>`` or ``platform:<id>``; the most
    specific assignment wins (squad, then tribe, then global, then Standard)."""
    __tablename__ = "export_assignments"
    __table_args__ = (UniqueConstraint("doc_kind", "scope_key", name="uq_export_assignment"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_key: Mapped[str] = mapped_column(String(32), nullable=False)
    template_id: Mapped[int] = mapped_column(ForeignKey("export_templates.id", ondelete="CASCADE"),
                                             nullable=False)
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# A password, role or status change ends the account's existing sessions,
# whichever screen made it (admin, access review, SSO group mapping...).
_SESSION_SENSITIVE = ("password_hash", "role", "status")


@event.listens_for(OrmSession, "before_flush")
def _bump_session_on_sensitive_change(session, flush_context, instances):
    from sqlalchemy import inspect as _inspect
    for obj in session.dirty:
        if not isinstance(obj, User):
            continue
        state = _inspect(obj)
        if any(state.attrs[a].history.has_changes() for a in _SESSION_SENSITIVE):
            if not state.attrs["session_version"].history.has_changes():
                obj.session_version = int(obj.session_version or 0) + 1


# A milestone remembers when it was finished: an OTD whose last milestone was
# finished after its committed date was delivered late. Leaving "done" forgets it.
@event.listens_for(RoadmapItem.status, "set")
def _stamp_done_at(target, value, oldvalue, initiator):
    if value == "done" and oldvalue != "done":
        target.done_at = utcnow()
    elif value != "done":
        target.done_at = None
