"use strict";
const issues = window.roadCostCatalog?.issues ?? [];
const year = document.querySelector("#year");
const query = document.querySelector("#query");
const body = document.querySelector("#issues");
const count = document.querySelector("#count");
const unknown = "待核验";

for (const value of [...new Set(issues.map(issue => issue.year).filter(Boolean))].sort((a, b) => b - a)) {
  year.add(new Option(value + " 年", value));
}

function dateOrUnknown(value) {
  return value || unknown;
}

function render() {
  const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const selected = issues.filter(issue => {
    const searchable = [issue.year, issue.title, issue.months, issue.total, issue.posted].filter(Boolean).join(" ").toLowerCase();
    return (!year.value || String(issue.year) === year.value) && words.every(word => searchable.includes(word));
  });
  count.textContent = window.roadCostCatalog ? `显示 ${selected.length} / ${issues.length} 期` : "期刊目录加载失败。";
  body.replaceChildren();
  if (!selected.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = 5;
    cell.textContent = "没有匹配的期刊。";
    return;
  }
  for (const issue of selected) {
    const row = body.insertRow();
    const label = issue.year ? `${issue.year} 年第 ${issue.number} 期` + (issue.total ? `（总第 ${issue.total} 期）` : "") : issue.title;
    for (const value of [label, dateOrUnknown(issue.months), dateOrUnknown(issue.signed), issue.posted]) {
      row.insertCell().textContent = value;
    }
    const source = row.insertCell();
    for (const [url, text] of [[issue.article, "公告"], [issue.pdf, "原刊 PDF"]]) {
      if (!url) continue;
      const link = document.createElement("a");
      link.href = url;
      link.textContent = text;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      source.append(link);
    }
  }
}

year.addEventListener("change", render);
query.addEventListener("input", render);
render();
