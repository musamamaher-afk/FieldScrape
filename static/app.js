let openJobId = null;

document.getElementById("advancedToggle").addEventListener("click", () => {
  const row = document.getElementById("advancedRow");
  row.style.display = row.style.display === "none" ? "flex" : "none";
});

document.getElementById("urlField").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    document.getElementById("startBtn").click();
  }
});

document.getElementById("startBtn").addEventListener("click", async () => {
  const errorEl = document.getElementById("intakeError");
  errorEl.textContent = "";

  const urlField = document.getElementById("urlField");
  const url = urlField.value.trim();
  const maxPages = parseInt(document.getElementById("maxPages").value, 10) || 25;

  if (!url) {
    errorEl.textContent = "Enter a website to scrape.";
    return;
  }

  const btn = document.getElementById("startBtn");
  btn.disabled = true;
  btn.textContent = "Starting...";

  const res = await fetch("/api/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ urls: [url], max_pages: maxPages }),
  });
  const data = await res.json();

  btn.disabled = false;
  btn.textContent = "Start scraping";

  if (!res.ok) {
    errorEl.textContent = data.error || "Could not start survey.";
    return;
  }

  urlField.value = "";
  refreshJobs();
});

function statusBadge(status) {
  if (status === "running" || status === "queued") {
    return `<span class="radar"></span><span class="status-stamp status-${status}">${status}</span>`;
  }
  return `<span class="status-stamp status-${status}">${status}</span>`;
}

function renderJobRow(job) {
  const isOpen = openJobId === job.id;
  return `
    <div class="job-card" data-job-id="${job.id}">
      <div class="job-row" onclick="toggleJob(${job.id})">
        ${statusBadge(job.status)}
        <span class="job-domain">${job.domain}</span>
        <span class="job-stat">${job.pages_crawled}/${job.max_pages} pages</span>
        <span class="job-stat">${job.email_count} email · ${job.phone_count} phone</span>
        <div class="job-actions">
          <button class="btn-small" onclick="event.stopPropagation(); downloadCsv(${job.id})">CSV</button>
          <button class="btn-small danger" onclick="event.stopPropagation(); deleteJob(${job.id})">Delete</button>
        </div>
      </div>
      <div class="job-detail ${isOpen ? "open" : ""}" id="detail-${job.id}"></div>
    </div>
  `;
}

async function refreshJobs() {
  const res = await fetch("/api/jobs");
  const jobs = await res.json();
  const listEl = document.getElementById("jobList");
  const emptyEl = document.getElementById("emptyState");

  if (!jobs.length) {
    listEl.innerHTML = "";
    emptyEl.style.display = "block";
    return;
  }
  emptyEl.style.display = "none";
  listEl.innerHTML = jobs.map(renderJobRow).join("");

  if (openJobId) {
    loadJobDetail(openJobId);
  }
}

async function toggleJob(jobId) {
  if (openJobId === jobId) {
    openJobId = null;
    refreshJobs();
    return;
  }
  openJobId = jobId;
  refreshJobs();
}

async function loadJobDetail(jobId) {
  const detailEl = document.getElementById(`detail-${jobId}`);
  if (!detailEl) return;
  detailEl.classList.add("open");

  const res = await fetch(`/api/jobs/${jobId}`);
  const job = await res.json();

  const contactsHtml = job.contacts.length
    ? `
      <table class="contacts-table">
        <thead><tr><th>Type</th><th>Value</th><th>Source page</th></tr></thead>
        <tbody>
          ${job.contacts.map(c => `
            <tr>
              <td>${c.type}</td>
              <td>${c.value}</td>
              <td class="source" title="${c.source_url}">${c.source_url}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `
    : `<p class="no-contacts">No contacts found yet.</p>`;

  detailEl.innerHTML = `
    <div class="detail-section-title">Log</div>
    <pre class="detail-log">${job.log || "Waiting to start..."}</pre>
    <div class="detail-section-title">Contacts found (${job.contacts.length})</div>
    ${contactsHtml}
  `;
}

async function downloadCsv(jobId) {
  window.location.href = `/api/jobs/${jobId}/csv`;
}

async function deleteJob(jobId) {
  if (!confirm("Delete this survey and its results?")) return;
  const res = await fetch(`/api/jobs/${jobId}`, { method: "DELETE" });
  const data = await res.json();
  if (!res.ok) {
    alert(data.error || "Could not delete.");
    return;
  }
  if (openJobId === jobId) openJobId = null;
  refreshJobs();
}

setInterval(refreshJobs, 2500);
refreshJobs();
