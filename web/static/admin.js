(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const status = $("status");

  function showStatus(text, ok = true) {
    status.textContent = text;
    status.className = "status " + (ok ? "ok" : "err");
    status.hidden = false;
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      ...options,
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "Erreur " + response.status);
    return body;
  }

  const fmt = (value) => {
    if (!value) return "";
    const date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
    return date.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  };

  function entry(title, meta, body, extra) {
    const li = document.createElement("li");
    const head = document.createElement("div");
    head.className = "head";
    const strong = document.createElement("strong");
    strong.textContent = title;
    const span = document.createElement("span");
    span.textContent = meta;
    head.append(strong, span);
    if (extra) head.appendChild(extra);
    li.appendChild(head);
    if (body) {
      const p = document.createElement("p");
      p.textContent = body;
      li.appendChild(p);
    }
    return li;
  }

  async function loadAlerts() {
    const list = $("alerts");
    try {
      const data = await api("/api/admin/alerts");
      list.innerHTML = "";
      const unseen = data.alerts.filter((a) => !a.seen).length;
      $("alerts-count").textContent = data.alerts.length
        ? `${unseen} non lue(s) sur ${data.alerts.length}`
        : "Aucune alerte pour l'instant.";
      if (!data.alerts.length) return;
      data.alerts.forEach((alert) => {
        const li = entry(alert.title, fmt(alert.created_at), alert.body);
        if (!alert.seen) {
          li.style.borderColor = "rgba(245,189,100,.5)";
          const btn = document.createElement("button");
          btn.className = "del";
          btn.textContent = "Lu";
          btn.addEventListener("click", async () => {
            await api(`/api/admin/alerts/${alert.id}/seen`, { method: "POST" });
            loadAlerts();
          });
          li.querySelector(".head").appendChild(btn);
        }
        list.appendChild(li);
      });
    } catch (error) {
      list.innerHTML = `<li>${error.message}</li>`;
    }
  }

  async function loadAnalytics() {
    try {
      const data = await api("/api/admin/analytics");
      const box = $("stats");
      box.innerHTML = "";
      [
        ["Conversations", data.sessions],
        ["Messages", data.messages],
        ["Devis", data.quotes],
        ["Numéros", data.leads],
      ].forEach(([label, value]) => {
        const div = document.createElement("div");
        div.className = "stat";
        div.innerHTML = `<strong>${value}</strong><span>${label}</span>`;
        box.appendChild(div);
      });

      const list = $("services");
      list.innerHTML = "";
      const max = Math.max(1, ...data.per_day.map((d) => d.messages));
      data.per_day.slice(-7).forEach((day) => {
        const li = document.createElement("li");
        li.className = "bar";
        const width = Math.round((day.messages / max) * 100);
        li.innerHTML = `<span>${day.day.slice(5)}</span><i style="width:${width}%"></i><span>${day.messages}</span>`;
        list.appendChild(li);
      });
      data.services.slice(0, 5).forEach((service) => {
        list.appendChild(entry(service.service, service.times + " demande(s)", ""));
      });
    } catch (_) {}
  }

  async function loadUnanswered() {
    const list = $("unanswered");
    try {
      const data = await api("/api/admin/unanswered");
      list.innerHTML = "";
      if (!data.questions.length) {
        list.innerHTML = '<li class="muted">Rien pour l\'instant : Aya répond à tout.</li>';
        return;
      }
      data.questions.forEach((item) => {
        const btn = document.createElement("button");
        btn.className = "del";
        btn.textContent = "Répondre";
        btn.addEventListener("click", () => {
          $("title").value = item.question;
          $("lang").value = item.lang || "fr";
          $("content").focus();
          window.scrollTo({ top: $("form").offsetTop - 80, behavior: "smooth" });
        });
        list.appendChild(entry(item.question, `${item.times} fois · ${fmt(item.last_seen)}`, "", btn));
      });
    } catch (error) {
      list.innerHTML = `<li>${error.message}</li>`;
    }
  }

  async function loadEntries() {
    const list = $("entries");
    try {
      const data = await api("/api/admin/knowledge");
      list.innerHTML = "";
      if (!data.entries.length) {
        list.innerHTML = '<li class="muted">Aucune information ajoutée.</li>';
        return;
      }
      data.entries.forEach((row) => {
        const del = document.createElement("button");
        del.className = "del";
        del.textContent = "Supprimer";
        del.addEventListener("click", async () => {
          del.disabled = true;
          try {
            await api(`/api/admin/knowledge/${row.id}`, { method: "DELETE" });
            loadEntries();
    loadAttente();
          } catch (error) {
            showStatus(error.message, false);
          }
        });
        list.appendChild(entry(row.title, `${(row.lang || "fr").toUpperCase()} · ${fmt(row.created_at)}`, row.content, del));
      });
    } catch (error) {
      list.innerHTML = `<li>${error.message}</li>`;
    }
  }

  async function loadAttente() {
    const list = $("attente");
    if (!list) return;
    try {
      const data = await api("/api/admin/apprendre/attente");
      list.innerHTML = "";
      if (!data.fiches.length) {
        list.innerHTML = '<li class="muted">Aucune fiche en attente.</li>';
        return;
      }
      data.fiches.forEach((row) => {
        const actions = document.createElement("span");
        const valider = document.createElement("button");
        valider.className = "ok";
        valider.textContent = "Valider";
        const ignorer = document.createElement("button");
        ignorer.className = "del";
        ignorer.textContent = "Ignorer";
        const envoyer = async (chemin, bouton) => {
          valider.disabled = true;
          ignorer.disabled = true;
          try {
            await api(`/api/admin/apprendre/${row.id}/${chemin}`, { method: "POST" });
            showStatus(chemin === "valider" ? "Fiche activée, Aya la connaît maintenant." : "Fiche supprimée.", true);
            loadAttente();
          } catch (error) {
            bouton.disabled = false;
            valider.disabled = false;
            ignorer.disabled = false;
            showStatus(error.message, false);
          }
        };
        valider.addEventListener("click", () => envoyer("valider", valider));
        ignorer.addEventListener("click", () => envoyer("ignorer", ignorer));
        actions.append(valider, ignorer);
        list.appendChild(entry(row.question || "Sans question", `en attente · ${row.source || "admin"}`, row.reponse, actions));
      });
    } catch (error) {
      list.innerHTML = `<li>${error.message}</li>`;
    }
  }

  async function loadQuotes() {
    const list = $("quotes");
    try {
      const data = await api("/api/quotes");
      list.innerHTML = "";
      if (!data.quotes.length) {
        list.innerHTML = '<li class="muted">Aucune demande pour l\'instant.</li>';
        return;
      }
      data.quotes.forEach((quote) => {
        const link = document.createElement("a");
        link.className = "link";
        link.href = `/api/quotes/${quote.id}/invoice.pdf`;
        link.target = "_blank";
        link.textContent = "Facture PDF";
        list.appendChild(entry(quote.service || "Service non précisé", fmt(quote.created_at), "Budget : " + (quote.budget || "non précisé"), link));
      });
    } catch (error) {
      list.innerHTML = `<li>${error.message}</li>`;
    }
  }

  async function loadLeads() {
    const list = $("leads");
    try {
      const data = await api("/api/leads");
      list.innerHTML = "";
      if (!data.leads.length) {
        list.innerHTML = '<li class="muted">Aucun numéro pour l\'instant.</li>';
        return;
      }
      data.leads.forEach((lead) => {
        const link = document.createElement("a");
        link.className = "link";
        link.href = `https://wa.me/${(lead.phone || "").replace(/[^\d]/g, "")}`;
        link.target = "_blank";
        link.textContent = "WhatsApp";
        list.appendChild(entry(lead.phone, fmt(lead.created_at), lead.note || "", link));
      });
    } catch (error) {
      list.innerHTML = `<li>${error.message}</li>`;
    }
  }

  async function loadUploads() {
    const list = $("uploads");
    try {
      const data = await api("/api/admin/alerts").catch(() => null);
      const files = await api("/api/admin/uploads").catch(() => ({ uploads: [] }));
      list.innerHTML = "";
      if (!files.uploads || !files.uploads.length) {
        list.innerHTML = '<li class="muted">Aucun fichier reçu.</li>';
        return;
      }
      files.uploads.forEach((file) => {
        const link = document.createElement("a");
        link.className = "link";
        link.href = `/api/admin/uploads/${file.id}`;
        link.target = "_blank";
        link.rel = "noopener";
        if (file.is_image) {
          // Aperçu de l'image reçue
          const thumb = document.createElement("img");
          thumb.src = link.href;
          thumb.alt = file.filename;
          thumb.style.cssText = "display:block;width:96px;height:96px;object-fit:cover;border-radius:10px;";
          link.appendChild(thumb);
        } else {
          link.textContent = "Ouvrir";
        }
        const who = file.client + (file.project ? ` · ${file.project}` : "");
        list.appendChild(entry(`${file.filename} — ${who}`, fmt(file.created_at), file.content_type || "", link));
      });
    } catch (_) {}
  }

  async function loadStatus() {
    try {
      const data = await api("/api/admin/status");
      // Plus aucune adresse IP : la session admin suffit.
      $("ip").textContent = data.is_admin ? "session admin active" : "session fermée";
      $("allowed").textContent = data.pin_configured ? "code admin configuré" : "aucun code admin";
      $("who").textContent = data.is_admin ? "Accès admin ouvert" : "Accès admin fermé";
    } catch (_) {}
  }

  $("form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = $("save");
    button.disabled = true;
    try {
      const payload = {
        lang: $("lang").value,
        title: $("title").value.trim(),
        content: $("content").value.trim(),
      };
      if (!payload.title || !payload.content) throw new Error("Sujet et information sont obligatoires.");
      await api("/api/admin/knowledge", { method: "POST", body: JSON.stringify(payload) });
      $("title").value = "";
      $("content").value = "";
      showStatus("Enregistré. Aya l'utilise dès maintenant.", true);
      await Promise.all([loadEntries(), loadUnanswered()]);
    } catch (error) {
      showStatus(error.message, false);
    } finally {
      button.disabled = false;
    }
  });


  async function loadClients() {
    const list = $("clients");
    if (!list) return;
    try {
      const data = await api("/api/admin/clients");
      const clients = data.clients || [];
      list.innerHTML = "";
      if (!clients.length) {
        list.innerHTML = "<li class='muted'>Aucun client pour le moment.</li>";
        return;
      }
      for (const c of clients) {
        const li = document.createElement("li");
        li.textContent = `${c.name} — ${c.service} (${c.stage}) · ${c.turns} message(s)`;
        list.appendChild(li);
      }
    } catch (error) {
      list.innerHTML = "<li class='muted'>Indisponible.</li>";
    }
  }

  async function loadOrders() {
    const list = $("orders");
    if (!list) return;
    try {
      const data = await api("/api/admin/orders");
      const orders = data.orders || [];
      list.innerHTML = orders.length ? "" : '<li class="empty">Aucune commande pour le moment.</li>';
      for (const o of orders) {
        const li = document.createElement("li");
        const when = new Date(o.created_at * 1000).toLocaleString("fr-FR");
        const head = document.createElement("div");
        head.className = "entry-head";
        const num = document.createElement("strong");
        num.textContent = "Commande #" + o.id;
        const badge = document.createElement("span");
        badge.className = "badge";
        badge.textContent = Number(o.total).toFixed(0) + " \u20ac";
        head.append(num, badge);
        const body = document.createElement("div");
        body.className = "entry-body";
        body.textContent = o.summary || "";
        const meta = document.createElement("div");
        meta.className = "entry-meta";
        meta.textContent = (o.customer || "\u2014") + " \u00b7 " + (o.address || "\u2014") + " \u00b7 " + when;
        li.append(head, body, meta);
        const invoice = document.createElement("a");
        invoice.href = "/api/admin/orders/" + o.id + "/invoice.pdf";
        invoice.className = "btn small";
        invoice.textContent = "Facture PDF";
        li.appendChild(invoice);
        list.appendChild(li);
      }
    } catch (error) {
      list.innerHTML = '<li class="empty">Impossible de charger les commandes.</li>';
    }
  }

  async function loadProducts() {
    const list = $("products");
    if (!list) return;
    try {
      const data = await api("/api/admin/products");
      list.innerHTML = "";
      for (const p of data.products || []) {
        const li = document.createElement("li");
        li.innerHTML =
          '<div class="entry-head"><strong>' + p.name + "</strong>" +
          '<span class="badge">' + Number(p.price).toFixed(0) + " \u20ac</span></div>" +
          '<div class="entry-meta">' + p.category + " \u00b7 " +
          (p.active ? "actif" : "retir\u00e9") + "</div>";
        const priceInput = document.createElement("input");
        priceInput.type = "number";
        priceInput.value = Number(p.price).toFixed(0);
        priceInput.className = "mini";
        const save = document.createElement("button");
        save.className = "btn small";
        save.textContent = "Prix";
        save.onclick = async () => {
          await api("/api/admin/products/" + p.id, {
            method: "PATCH",
            body: JSON.stringify({ price: Number(priceInput.value) }),
          });
          showStatus("Prix mis \u00e0 jour.", true);
          loadProducts();
        };
        const row = document.createElement("div");
        row.className = "form-row";
        row.append(priceInput, save);
        li.appendChild(row);
        list.appendChild(li);
      }
    } catch (error) {
      list.innerHTML = '<li class="empty">Catalogue indisponible.</li>';
    }
  }

  const productForm = $("product-form");
  if (productForm) {
    productForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await api("/api/admin/products", {
          method: "POST",
          body: JSON.stringify({
            name: $("p-name").value.trim(),
            price: Number($("p-price").value || 0),
            description: $("p-desc").value.trim(),
          }),
        });
        $("p-name").value = "";
        $("p-price").value = "";
        $("p-desc").value = "";
        showStatus("Offre ajout\u00e9e.", true);
        loadProducts();
      } catch (error) {
        showStatus(error.message, false);
      }
    });
  }

  loadStatus();
  loadAlerts();
  loadAnalytics();
  loadUnanswered();
  loadEntries();
  loadQuotes();
  loadLeads();
  loadUploads();
  loadClients();
  loadOrders();
  loadProducts();
})();
