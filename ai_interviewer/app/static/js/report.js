const interviewId = sessionStorage.getItem("interviewId");
const labels = {
  technical_knowledge: ["Technical knowledge", 30],
  resume_project_understanding: ["Resume & projects", 20],
  problem_solving: ["Problem solving", 20],
  communication_clarity: ["Communication", 15],
  answer_relevance_completeness: ["Relevance & completeness", 15]
};

function escapeHtml(value) {
  const element = document.createElement("div");
  element.textContent = String(value);
  return element.innerHTML;
}

function listItems(element, values) {
  element.innerHTML = values.map(value => `<li>${escapeHtml(value)}</li>`).join("");
}

fetch(`/api/v1/interviews/${interviewId}/report`)
  .then(response => response.json().then(data => ({ok: response.ok, data})))
  .then(({ok, data}) => {
    if (!ok) throw new Error(data.detail || "Report unavailable.");
    document.querySelector("#applicant-name").textContent = data.applicant_name;
    document.querySelector("#role-and-date").textContent =
      `${data.job_role} · ${new Date(data.interview_date).toLocaleDateString()}`;
    document.querySelector("#overall-score").textContent = Math.round(data.overall_score);
    document.querySelector(".score-ring").style.setProperty("--score", `${data.overall_score}%`);
    document.querySelector("#category-scores").innerHTML = Object.entries(labels).map(([key, [label, max]]) => {
      const score = data.category_scores[key];
      return `<div class="score-item"><strong>${label}</strong><div class="bar"><i style="width:${(score / max) * 100}%"></i></div><span>${score} / ${max}</span></div>`;
    }).join("");
    listItems(document.querySelector("#strengths"), data.strengths);
    listItems(document.querySelector("#weaknesses"), data.weaknesses);
    listItems(document.querySelector("#suggestions"), data.improvement_suggestions);
    document.querySelector("#topics").innerHTML = data.recommended_topics.map(topic =>
      `<span>${escapeHtml(topic)}</span>`
    ).join("");
    document.querySelector("#answer-feedback").innerHTML = data.answer_feedback.map(item =>
      `<article class="feedback-item"><strong>${escapeHtml(item.question)}</strong><p>${escapeHtml(item.answer)}</p><p>${escapeHtml(item.feedback)}</p><b>Score: ${item.score}/100</b></article>`
    ).join("");
    document.querySelector("#report-loading").classList.add("d-none");
    document.querySelector("#report").classList.remove("d-none");
  })
  .catch(error => {
    document.querySelector("#report-loading").innerHTML = `<div class="alert alert-danger">${escapeHtml(error.message)}</div>`;
  });
