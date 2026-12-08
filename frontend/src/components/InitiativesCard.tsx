// InitiativesCard: the initiatives a squad contributes to, read from its jalons
// (every jalon belongs to one initiative of the tribe since 5.0, docs/41). One
// line per initiative: its tag, its title, and how many of the squad's jalons
// of the year it holds. Always shown, with an explicit empty state.
import { Link } from "react-router-dom";
import { RoadmapItem } from "../types";
import { useI18n } from "../i18n";
import { Collapsible } from "./ui";
import { Sorted, SortTh } from "./tableView";

type Row = { id: number; tag: string; title: string; jalons: number };

/** The initiatives of a squad's jalons, derived on the client from the jalons
 *  themselves (initiative_tag, initiative_title): no extra request, and always
 *  in step with the roadmap shown below it. */
export function InitiativesCard({ items, year, editTo, editLabel }: {
  items: RoadmapItem[]; year: number; editTo?: string; editLabel?: string;
}) {
  const { t } = useI18n();
  const byId = new Map<number, Row>();
  for (const r of items) {
    const row = byId.get(r.initiative_id)
      ?? { id: r.initiative_id, tag: r.initiative_tag ?? `#${r.initiative_id}`, title: r.initiative_title ?? "", jalons: 0 };
    row.jalons += 1;
    byId.set(r.initiative_id, row);
  }
  const rows = Array.from(byId.values());
  return (
    <Collapsible title={t("nav.initiatives")} defaultOpen
                 subtitle={t("init.collapsed_hint", { n: rows.length })}
                 right={editTo ? <Link to={editTo} className="small">{editLabel}</Link> : undefined}>
      {rows.length === 0 ? (
        <div className="small muted">{t("squad.init_empty", { year })}</div>
      ) : (
        <>
          <div className="small muted" style={{ marginBottom: 8 }}>{t("squad.init_hint")}</div>
          <Sorted storageKey="squad.initiatives" rows={rows}
                  cols={[{ key: "tag", value: (i: Row) => i.tag }, { key: "title", value: (i: Row) => i.title },
                         { key: "jalons", value: (i: Row) => i.jalons }]}>{(v) => (
            <table className="init-tbl">
              <thead><tr>
                <SortTh view={v} col="tag">{t("squad.init_h_tag")}</SortTh>
                <SortTh view={v} col="title">{t("squad.init_h_title")}</SortTh>
                <SortTh view={v} col="jalons">{t("squad.init_h_jalons")}</SortTh>
              </tr></thead>
              <tbody>
                {v.rows.map((i) => (
                  <tr key={i.id}>
                    <td><strong>{i.tag}</strong></td>
                    <td>{i.title || "-"}</td>
                    <td>{i.jalons}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}</Sorted>
        </>
      )}
    </Collapsible>
  );
}
