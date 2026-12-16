async function apiRequest(url, options = {}) {
  const headers = options.headers || {};
  if (!(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const response = await fetch(url, {...options, headers});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string"
      ? data.detail
      : data.detail?.[0]?.msg || "The request could not be completed.";
    throw new Error(detail);
  }
  return data;
}

function showError(message) {
  const element = document.querySelector("#form-error");
  element.textContent = message;
  element.classList.remove("d-none");
}

function setLoading(button, loading) {
  button.disabled = loading;
  if (loading) {
    button.dataset.label = button.textContent;
    button.textContent = "Please wait…";
  } else {
    button.textContent = button.dataset.label || "Continue";
  }
}
