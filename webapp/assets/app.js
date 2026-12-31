(() => {
  "use strict";

  const tg = window.Telegram && window.Telegram.WebApp;
  const state = { questOffer: null, me: null, initialized: false, avatars: [], avatarImages: {}, avatarNotice: "", inventory: [], shop: [], world: null, quests: null, skills: null, crafting: null, upgrades: [], social: null, story: null, battle: null, battleRequest: null, battleNotice: "", worldNotice: "", feedbackNotice: "", feedbackStatus: null, feedbackStatusLoading: false, promoCodes: [], promoNotice: "", tab: "character", inventoryFilter: "all" };
  const $ = (id) => document.getElementById(id);

  function configureWinterEvent() {
    const banner = $("winter-event-banner");
    if (!banner) return;
    const now = new Date();
    const start = new Date(2026, 11, 30, 0, 0, 0);
    const end = new Date(2027, 0, 16, 0, 0, 0);
    const active = now >= start && now < end;
    banner.classList.toggle("hidden", !active);
  }

  function show(id) {
    ["loading", "outside", "error", "game", "navigation", "nav-scroll-hint"].forEach((key) => $(key).classList.add("hidden"));
    $(id).classList.remove("hidden");
    if (id === "game") { $("navigation").classList.remove("hidden"); $("nav-scroll-hint").classList.remove("hidden"); }
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  async function api(path, options = {}) {
    const method = options.method || "GET";
    const headers = { "Authorization": "tma " + tg.initData, "Accept": "application/json" };
    const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
    if (options.body !== undefined && !isFormData) headers["Content-Type"] = "application/json";
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 15000);
    let response;
    try {
      response = await fetch(path, {
        method,
        headers,
        body: options.body === undefined ? undefined : (isFormData ? options.body : JSON.stringify(options.body)),
        credentials: "same-origin",
        cache: "no-store",
        signal: controller.signal
      });
    } catch (error) {
      if (error && error.name === "AbortError") throw new Error("request_timeout");
      throw error;
    } finally {
      clearTimeout(timeoutId);
    }
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      const code = payload && payload.error && payload.error.code ? payload.error.code : "request_failed";
      throw new Error(code);
    }
    return payload.data;
  }

  function heroClassName(hero) {
    return ({ cyborg: "🛡️ Рыцарь", ninja: "🗡️ Ассасин", psionic: "🔮 Маг" })[hero] || hero;
  }

  function renderHeader() {
    const p = state.me.player;
    const founder = state.me.founder && state.me.founder.is_founder;
    $("player-name").textContent = p.name + (founder ? " · FOUNDER" : "");
    $("player-name").classList.toggle("founder-name", Boolean(founder));
    $("player-name").title = founder ? "Создатель NEXUS: TOWER OF ABYSS" : "";
    $("player-hero").textContent = heroClassName(p.hero);
    $("player-level").textContent = "УРОВЕНЬ " + p.level;
    $("player-xp").textContent = p.xp + " XP";
    $("xp-fill").style.width = Math.max(0, Math.min(100, (p.xp % 500) / 5)) + "%";
    $("player-hp").textContent = (p.current_hp ?? p.hp) + " / " + p.hp;
    $("player-credits").textContent = p.credits.toLocaleString("ru-RU");
    $("player-damage").textContent = p.damage;
    $("player-armor").textContent = p.armor;
    $("player-floor").textContent = p.floor;
    const activeAvatar = state.avatars.find((avatar) => avatar.is_active && state.avatarImages[avatar.id]);
    const avatar = $("player-avatar");
    if (founder) {
      const image = element("img", "player-avatar-image founder-avatar-image");
      image.src = state.me.founder.avatar_url;
      image.alt = "Символ Создателя NEXUS";
      image.decoding = "async";
      avatar.replaceChildren(image);
      avatar.setAttribute("aria-label", "Аватар Создателя NEXUS");
    } else if (activeAvatar) {
      const image = element("img", "player-avatar-image");
      image.src = state.avatarImages[activeAvatar.id];
      image.alt = "Аватар персонажа";
      image.decoding = "async";
      image.addEventListener("error", () => {
        if (avatar.contains(image)) {
          avatar.replaceChildren(element("span", "player-avatar-fallback", "✦"));
        }
      }, { once: true });
      avatar.replaceChildren(image);
    } else if (!avatar.querySelector(".player-avatar-fallback")) {
      avatar.replaceChildren(element("span", "player-avatar-fallback", "✦"));
    }
  }

  async function loadAvatars() {
    // The founder profile uses its dedicated avatar URL; loading every
    // approved player avatar here only wastes mobile memory and bandwidth.
    if (state.me && state.me.founder && state.me.founder.is_founder) return;
    const result = await api("/api/v1/avatars");
    state.avatars = result.avatars || [];
    const active = state.avatars.find((avatar) => avatar.status === "approved" && avatar.is_active);
    if (!active) {
      state.avatarImages = {};
      return;
    }
    try {
      const response = await fetch("/api/v1/avatars/" + active.id + "/image", {
        headers: { "Authorization": "tma " + tg.initData },
        credentials: "same-origin",
        cache: "no-store"
      });
      if (!response.ok) return;
      const blob = await response.blob();
      if (!blob.size || !["image/jpeg", "image/png", "image/webp"].includes(String(blob.type).toLowerCase())) return;
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : "");
        reader.onerror = () => reject(new Error("avatar_image_read_failed"));
        reader.readAsDataURL(blob);
      });
      state.avatarImages = dataUrl ? { [active.id]: dataUrl } : {};
    } catch (_) {
      // Avatar decoration is optional; never affect the playable interface.
    }
  }
  function renderAvatarManager(container) {
    const panel = element("section", "avatar-manager");
    const heading = element("div", "avatar-manager-heading");
    const title = element("div", "avatar-manager-title");
    title.append(element("span", "avatar-manager-mark", "✦"), element("div", "", "АВАТАР ПУТНИКА"));
    heading.append(title);
    panel.append(heading);
    panel.append(element("p", "avatar-description",
      "У персонажа может быть только один аватар. Его можно заменить или убрать. Каждое новое изображение проходит обязательную автоматическую проверку; спорные случаи проверяются вручную."));
    if (state.avatarNotice) panel.append(element("p", "avatar-notice", state.avatarNotice));

    const current = state.avatars.find((avatar) => avatar.status === "approved" && avatar.is_active);
    const pending = state.avatars.find((avatar) => avatar.status === "pending");
    if (current && state.avatarImages[current.id]) {
      const preview = element("div", "avatar-current-preview");
      const image = element("img", "avatar-thumb");
      image.src = state.avatarImages[current.id];
      image.alt = "Текущий аватар персонажа";
      preview.append(image, element("span", "", "ТЕКУЩИЙ АВАТАР"));
      panel.append(preview);
    } else if (!current) {
      panel.append(element("p", "avatar-empty", "Сейчас установлен стандартный символ персонажа."));
    }
    if (pending) {
      panel.append(element("p", "avatar-notice", "Новое изображение проходит проверку. Текущий аватар останется установленным до одобрения."));
    }

    const picker = element("div", "avatar-picker");
    const upload = element("input", "avatar-file-input");
    upload.type = "file";
    upload.accept = "image/jpeg,image/png,image/webp";
    upload.setAttribute("aria-label", "Выбрать изображение для аватара");
    const choose = element("button", "avatar-choose-button", current ? "＋  ВЫБРАТЬ НОВЫЙ АВАТАР" : "＋  ВЫБРАТЬ АВАТАР");
    choose.type = "button";
    choose.disabled = Boolean(pending);
    const selectedFile = element("span", "avatar-file-name", "JPG · PNG · WEBP · до 2 МБ");
    upload.addEventListener("change", () => {
      selectedFile.textContent = upload.files && upload.files[0] ? upload.files[0].name : "JPG · PNG · WEBP · до 2 МБ";
      selectedFile.classList.toggle("selected", Boolean(upload.files && upload.files[0]));
    });
    choose.addEventListener("click", () => upload.click());
    picker.append(choose, selectedFile);
    panel.append(picker, upload);

    const send = element("button", "primary-button avatar-upload-button", "ОТПРАВИТЬ НА ПРОВЕРКУ");
    send.type = "button";
    send.disabled = Boolean(pending);
    send.addEventListener("click", async () => {
      const file = upload.files && upload.files[0];
      if (!file) { state.avatarNotice = "Сначала выбери изображение."; renderAvatarManager($("avatar-modal-content")); return; }
      if (file.size > 2 * 1024 * 1024) { state.avatarNotice = "Файл больше 2 МБ. Выбери изображение меньшего размера."; renderAvatarManager($("avatar-modal-content")); return; }
      const form = new FormData();
      form.append("avatar", file);
      send.disabled = true;
      choose.disabled = true;
      send.textContent = "ПРОВЕРЯЕМ…";
      try {
        const uploadResult = await api("/api/v1/avatars", { method: "POST", body: form });
        if (uploadResult.status === "approved") {
          state.avatarNotice = "✓ Проверка пройдена. Новый аватар установлен.";
        } else if (uploadResult.status === "rejected") {
          state.avatarNotice = "Изображение отклонено: " + (uploadResult.reason || "оно не соответствует правилам.") + " Текущий аватар не изменён.";
        } else {
          state.avatarNotice = "Изображение отправлено на дополнительную ручную проверку. Текущий аватар пока остаётся.";
        }
        await loadAvatars();
        renderHeader();
      } catch (error) {
        const messages = {
          avatar_too_large: "Файл больше 2 МБ.",
          unsupported_avatar_format: "Поддерживаются только JPG, PNG и WebP.",
          animated_avatar_not_allowed: "Анимированные изображения не принимаются.",
          invalid_avatar_image: "Файл повреждён или не является изображением.",
          avatar_review_unavailable: "Автоматическая проверка сейчас недоступна. Попробуй позже.",
          avatar_review_delivery_failed: "Не удалось передать изображение на проверку. Попробуй позже."
        };
        state.avatarNotice = messages[error.message] || "Не удалось загрузить изображение. Попробуй позже.";
      }
      renderAvatarManager($("avatar-modal-content"));
    });
    panel.append(send);

    if (current || pending) {
      const remove = element("button", "avatar-select-button", "УБРАТЬ АВАТАР");
      remove.type = "button";
      remove.addEventListener("click", async () => {
        remove.disabled = true;
        try {
          await api("/api/v1/avatars", { method: "DELETE" });
          state.avatarNotice = "Аватар убран. Используется стандартный символ.";
          await loadAvatars();
          renderHeader();
        } catch (_) {
          state.avatarNotice = "Не удалось убрать аватар. Попробуй ещё раз.";
        }
        renderAvatarManager($("avatar-modal-content"));
      });
      panel.append(remove);
    }
    container.append(panel);
  }

  function openAvatarManager() {
    const modal = $("avatar-modal");
    renderAvatarManager($("avatar-modal-content"));
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("avatar-modal-open");
    $("avatar-modal-close").focus();
  }

  function closeAvatarManager() {
    const modal = $("avatar-modal");
    modal.classList.add("hidden");
    modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("avatar-modal-open");
    $("player-avatar").focus();
  }

  function addDetailGrid(entries) {
    const grid = element("div", "detail-grid");
    entries.forEach(([label, value]) => {
      const card = element("div", "detail-card");
      card.append(element("span", "", label), element("strong", "", String(value)));
      grid.append(card);
    });
    return grid;
  }

  function renderCharacter(container) {
    const p = state.me.player;

    // Give first-time and early-game players one obvious next action without
    // hiding or changing any existing game systems.
    if (Number(p.level) <= 1 && Number(p.floor) <= 1) {
      const onboarding = element("section", "quick-actions");
      onboarding.append(element("div", "quick-actions-heading", "ТВОЁ ПЕРВОЕ ПРИКЛЮЧЕНИЕ"));
      onboarding.append(element("p", "guide-intro",
        "Твой первый маршрут — три простых действия. Сюжет необязателен: можешь свободно исследовать мир в любом направлении."));
      const steps = element("ol", "onboarding-steps");
      [
        "Открой карту и выбери направление движения.",
        "На новой клетке нажми «Исследовать мир», чтобы встретить событие, или «Обыскать местность», чтобы искать добычу.",
        "Побеждай противников, собирай награды и возвращайся к исследованию."
      ].forEach((label) => steps.append(element("li", "", label)));
      onboarding.append(steps);
      const start = element("button", "world-explore-button", "🧭 НАЧАТЬ ПУТЕШЕСТВИЕ");
      start.type = "button";
      start.addEventListener("click", () => renderTab("world"));
      const guide = element("button", "item-action-button secondary", "📖 ПОСМОТРЕТЬ ИНСТРУКЦИЮ");
      guide.type = "button";
      guide.addEventListener("click", () => renderTab("guide"));
      onboarding.append(start, guide);
      container.append(onboarding);
    }

    container.append(addDetailGrid([
      ["ИМЯ ПЕРСОНАЖА", p.name],
      ["КЛАСС", heroClassName(p.hero)],
      ["УРОВЕНЬ", p.level],
      ["ОПЫТ", p.xp + " XP"],
      ["ЗДОРОВЬЕ", p.hp + " HP"],
      ["ЭТАЖ", p.floor],
      ["АТАКА", p.damage],
      ["ЗАЩИТА", p.armor],
      ["КРЕДИТЫ", p.credits.toLocaleString("ru-RU")],
      ["БАШНЯ", p.tower_cleared ? "Пройдена" : "Не завершена"]
    ]));

    const quick = element("div", "quick-actions");
    quick.append(element("div", "quick-actions-heading", "БЫСТРЫЕ ДЕЙСТВИЯ"));
    const actions = [
      ["world", "⌖", "ИССЛЕДОВАТЬ МИР", "Локации и находки"],
      ["quests", "▤", "МОИ ЗАДАНИЯ", "Цели и награды"],
      ["battle", "⚔", "АРЕНА БАШНИ", "Сражения и этажи"],
      ["inventory", "⚒", "ОТКРЫТЬ СУМКУ", "Экипировка и предметы"],
      ["skills", "✧", "РАЗВИТИЕ ГЕРОЯ", "Навыки и специализация"],
      ["crafting", "⚒", "МАСТЕРСКАЯ", "Создание экипировки"],
      ["social", "♧", "СООБЩЕСТВО", "Гильдия и обмен"],
      ["story", "✦", "ПРОДОЛЖИТЬ СЮЖЕТ", "Выбор и последствия"],
      ["shop", "◈", "ТОРГОВАТЬ", "Покупка и продажа"],
      ["feedback", "✉", "ОБРАТНАЯ СВЯЗЬ", "Баги и предложения"],
      ["guide", "❔", "КАК ИГРАТЬ", "Инструкция для новичка"]
    ];
    const grid = element("div", "quick-actions-grid");
    actions.forEach(([tab, icon, label, hint]) => {
      const button = element("button", "quick-action-button");
      button.type = "button";
      button.append(element("span", "quick-action-icon", icon));
      const copy = element("span", "quick-action-copy");
      copy.append(element("strong", "", label), element("small", "", hint));
      button.append(copy, element("span", "quick-action-arrow", "›"));
      button.addEventListener("click", () => renderTab(tab));
      grid.append(button);
    });
    quick.append(grid);
    container.append(quick);
    renderPromoPanel(container);
  }

  async function refreshPromoCodes() {
    const result = await api("/api/v1/promo/admin");
    state.promoCodes = result.codes || [];
  }

  function renderPromoPanel(container) {
    const panel = element("section", "promo-panel");
    panel.append(element("div", "eyebrow", "НАГРАДЫ БЕЗДНЫ"));
    panel.append(element("h3", "", "Промокоды"));
    const intro = element("p", "promo-intro",
      "Здесь можно обменять специальный код на награду. Код публикуется в официальных объявлениях игры.");
    panel.append(intro);

    const playerSteps = element("div", "promo-steps");
    playerSteps.append(element("strong", "", "Как получить награду"));
    playerSteps.append(element("span", "", "1. Скопируй промокод из объявления."));
    playerSteps.append(element("span", "", "2. Вставь его в поле ниже."));
    playerSteps.append(element("span", "", "3. Нажми «Активировать» — награда сразу поступит герою."));
    panel.append(playerSteps);

    const redeemLabel = element("label", "promo-field-label", "ТВОЙ ПРОМОКОД");
    const redeemRow = element("div", "promo-form-row");
    const redeemInput = element("input", "social-input");
    redeemInput.type = "text";
    redeemInput.maxLength = 32;
    redeemInput.autocomplete = "off";
    redeemInput.autocapitalize = "characters";
    redeemInput.spellcheck = false;
    redeemInput.placeholder = "Например, ABYSS500";
    redeemInput.setAttribute("aria-label", "Промокод для активации");
    redeemInput.addEventListener("input", () => {
      redeemInput.value = redeemInput.value.toUpperCase().replace(/\s+/g, "");
    });
    const redeemButton = element("button", "primary-button", "АКТИВИРОВАТЬ");
    redeemButton.type = "button";
    redeemButton.addEventListener("click", async () => {
      if (redeemButton.disabled) return;
      const code = redeemInput.value.trim().toUpperCase();
      if (!code) {
        state.promoNotice = "Введи код из официального объявления.";
        renderTab("character");
        return;
      }
      redeemButton.disabled = true;
      redeemButton.textContent = "ПРОВЕРЯЕМ…";
      try {
        const result = await api("/api/v1/promo/redeem", { method: "POST", body: { code } });
        state.me.player = result.player;
        state.promoNotice = "✓ " + result.reward.code + " активирован! Начислено: +" +
          result.reward.credits + " кредитов и +" + result.reward.xp + " XP.";
        renderHeader();
        renderTab("character");
      } catch (error) {
        const messages = {
          promo_invalid: "Код не найден. Проверь символы и попробуй ещё раз.",
          promo_expired: "Срок действия этого кода уже закончился.",
          promo_exhausted: "Все активации этого кода уже использованы.",
          promo_already_used: "Ты уже активировал этот код на своём аккаунте.",
          promo_no_player: "Сначала создай персонажа."
        };
        state.promoNotice = messages[error.message] || "Не удалось проверить код. Попробуй немного позже.";
        renderTab("character");
      }
    });
    redeemRow.append(redeemInput, redeemButton);
    panel.append(redeemLabel, redeemRow);
    panel.append(element("p", "promo-hint", "Каждый код действует один раз на аккаунт. У некоторых кодов есть общий лимит и дата окончания."));
    if (state.promoNotice) panel.append(element("p", "promo-notice", state.promoNotice));

    if (state.me.promo_access && state.me.promo_access.is_creator) {
      const admin = element("div", "promo-admin");
      admin.append(element("div", "eyebrow", "ПАНЕЛЬ СОЗДАТЕЛЯ"));
      admin.append(element("h3", "", "Создать промокод"));
      admin.append(element("p", "promo-admin-intro",
        "Заполни форму. Игроки увидят только сам код и смогут активировать его в игре или через команду бота."));
      const fields = element("div", "promo-admin-fields");

      function addPromoField(labelText, hintText, input) {
        const wrap = element("div", "promo-field");
        const label = element("label", "promo-field-label", labelText);
        label.htmlFor = "promo-" + input.name;
        input.id = label.htmlFor;
        wrap.append(label, input);
        if (hintText) wrap.append(element("small", "promo-field-hint", hintText));
        fields.append(wrap);
      }

      const codeInput = element("input", "social-input");
      codeInput.type = "text";
      codeInput.name = "code";
      codeInput.maxLength = 32;
      codeInput.placeholder = "Например, ABYSS500";
      codeInput.autocomplete = "off";
      codeInput.autocapitalize = "characters";
      codeInput.spellcheck = false;
      codeInput.addEventListener("input", () => {
        codeInput.value = codeInput.value.toUpperCase().replace(/\s+/g, "");
      });

      const creditsInput = element("input", "social-input");
      creditsInput.type = "number"; creditsInput.name = "credits";
      creditsInput.min = "0"; creditsInput.max = "1000000"; creditsInput.step = "1"; creditsInput.value = "500";

      const xpInput = element("input", "social-input");
      xpInput.type = "number"; xpInput.name = "xp";
      xpInput.min = "0"; xpInput.max = "1000000"; xpInput.step = "1"; xpInput.value = "100";

      const limitInput = element("input", "social-input");
      limitInput.type = "number"; limitInput.name = "limit";
      limitInput.min = "1"; limitInput.max = "100000"; limitInput.step = "1"; limitInput.value = "100";

      const daysInput = element("input", "social-input");
      daysInput.type = "number"; daysInput.name = "days";
      daysInput.min = "0"; daysInput.max = "3650"; daysInput.step = "1"; daysInput.value = "0";

      addPromoField("НАЗВАНИЕ КОДА", "Латинские буквы, цифры, дефис или _. До 32 символов.", codeInput);
      addPromoField("КРЕДИТЫ", "Сколько кредитов получит каждый игрок.", creditsInput);
      addPromoField("ОПЫТ (XP)", "Сколько опыта получит каждый игрок.", xpInput);
      addPromoField("ОБЩИЙ ЛИМИТ", "Сколько игроков смогут активировать код.", limitInput);
      addPromoField("СРОК ДЕЙСТВИЯ, ДНЕЙ", "0 — без ограничения по времени.", daysInput);
      admin.append(fields);

      const example = element("div", "promo-example");
      example.append(element("strong", "", "Пример настройки"));
      example.append(element("span", "", "ABYSS500 · 500 кредитов · 100 XP · до 100 активаций · без срока"));
      admin.append(example);

      const createButton = element("button", "primary-button promo-create-button", "＋ СОЗДАТЬ ПРОМОКОД");
      createButton.type = "button";
      createButton.addEventListener("click", async () => {
        if (createButton.disabled) return;
        const payload = {
          action: "create",
          code: codeInput.value.trim().toUpperCase(),
          credits: Number(creditsInput.value),
          xp: Number(xpInput.value),
          max_uses: Number(limitInput.value),
          days: Number(daysInput.value)
        };
        const validCode = /^[A-Z0-9_-]{1,32}$/.test(payload.code);
        const validNumbers = Number.isInteger(payload.credits) && payload.credits >= 0 && payload.credits <= 1000000 &&
          Number.isInteger(payload.xp) && payload.xp >= 0 && payload.xp <= 1000000 &&
          Number.isInteger(payload.max_uses) && payload.max_uses >= 1 && payload.max_uses <= 100000 &&
          Number.isInteger(payload.days) && payload.days >= 0 && payload.days <= 3650;
        if (!validCode || !validNumbers) {
          state.promoNotice = "Проверь поля: код — латиница/цифры, лимит — от 1, остальные числа — от 0.";
          renderTab("character");
          return;
        }
        createButton.disabled = true;
        createButton.textContent = "СОЗДАЁМ…";
        try {
          const result = await api("/api/v1/promo/admin", { method: "POST", body: payload });
          // The server has confirmed creation. Never let a separate list refresh
          // failure overwrite this successful result.
          state.promoNotice = "✓ ПРОМОКОД СОЗДАН: " + result.code +
            ". Награда: +" + payload.credits + " кредитов и +" + payload.xp +
            " XP · лимит: " + payload.max_uses + " активаций.";
          codeInput.value = "";
          try {
            await refreshPromoCodes();
          } catch (_) {
            state.promoNotice += " Сам код создан, но список временно не обновился. Нажми «Обновить список».";
          }
        } catch (error) {
          state.promoNotice = error.message === "promo_code_exists" ? "Такой код уже существует. Придумай другое название."
            : error.message === "creator_only" ? "Доступ создателя не подтверждён."
            : error.message === "invalid_promo_admin_request" ? "Проверь код, награду, лимит и срок действия."
            : "Не удалось отправить запрос на создание. Код не подтверждён сервером.";
        }
        renderTab("character");
      });
      admin.append(createButton);

      const listHead = element("div", "promo-list-head");
      listHead.append(element("div", "eyebrow", "УПРАВЛЕНИЕ"));
      listHead.append(element("h3", "", "Созданные промокоды"));
      const refreshButton = element("button", "promo-refresh-button", "Обновить список");
      refreshButton.type = "button";
      refreshButton.addEventListener("click", async () => {
        refreshButton.disabled = true;
        refreshButton.textContent = "ЗАГРУЗКА…";
        try {
          await refreshPromoCodes();
          state.promoNotice = "Список промокодов обновлён.";
        } catch (_) {
          state.promoNotice = "Не удалось загрузить список. Попробуй ещё раз.";
        }
        renderTab("character");
      });
      listHead.append(refreshButton);
      admin.append(listHead);

      if (!state.promoCodes.length) {
        admin.append(element("p", "promo-empty", "Пока нет созданных кодов. Заполни форму выше, чтобы выпустить первый."));
      }
      state.promoCodes.forEach((promo) => {
        const row = element("article", "promo-code-row");
        const details = element("div", "promo-code-copy");
        details.append(element("strong", "", promo.code));
        const expiry = promo.expires_at ? new Date(promo.expires_at * 1000).toLocaleDateString("ru-RU") : "Без срока";
        details.append(element("span", "promo-reward", "+" + promo.credits + " кредитов  ·  +" + promo.xp + " XP"));
        details.append(element("small", "", "Использовано: " + promo.uses + " из " + promo.max_uses));
        details.append(element("small", "", "Действует: " + expiry));
        const statusText = promo.status === "active" ? "ДЕЙСТВУЕТ" : promo.status === "expired" ? "СРОК ИСТЁК" : "ЛИМИТ ИСЧЕРПАН";
        const status = element("span", "promo-status " + (promo.status === "active" ? "is-active" : "is-ended"), statusText);
        details.append(status);
        if (promo.status === "active") {
          const remove = element("button", "item-action-button secondary promo-disable-button", "ОТКЛЮЧИТЬ КОД");
          remove.type = "button";
          remove.addEventListener("click", async () => {
            if (remove.disabled || !window.confirm("Отключить промокод " + promo.code + "? Игроки больше не смогут его активировать.")) return;
            remove.disabled = true;
            remove.textContent = "ОТКЛЮЧАЕМ…";
            try {
              await api("/api/v1/promo/admin", { method: "POST", body: { action: "delete", code: promo.code } });
              state.promoNotice = "Промокод " + promo.code + " отключён.";
              await refreshPromoCodes();
            } catch (_) {
              state.promoNotice = "Не удалось отключить промокод. Попробуй ещё раз.";
            }
            renderTab("character");
          });
          row.append(details, remove);
        } else {
          row.append(details);
        }
        admin.append(row);
      });
      panel.append(admin);
    }
    container.append(panel);
  }

  const GAME_ASSET_ROOT = "/app/assets/game_assets/";

  function gameImage(path, className, alt) {
    const image = element("img", className || "game-asset-image");
    image.src = GAME_ASSET_ROOT + path;
    image.alt = alt || "";
    image.loading = "lazy";
    image.decoding = "async";
    image.addEventListener("error", () => image.remove(), { once: true });
    return image;
  }

  function displayItemName(name) {
    return String(name || "")
      .replace(/[\p{Extended_Pictographic}\uFE0F\u200D]/gu, "")
      .replace(/\s{2,}/g, " ")
      .trim();
  }

  function itemAsset(item) {
    const id = String(item && item.id || "").toLowerCase();
    const exact = {
      iron_sword: "weapons/iron_sword.png",
      steel_sword: "weapons/steel_sword.png",
      abyss_blade: "weapons/violet_sword.png",
      hunter_blade: "weapons/dark_sword.png",
      runic_saber: "weapons/gold_sword.png",
      storm_halberd: "weapons/war_axe.png",
      dragon_fang: "weapons/flame_sword.png",
      void_reaper: "weapons/rune_staff.png",
      steel_armor: "armor/iron_chestplate.png",
      reinforced_armor: "armor/gold_chestplate.png",
      guardian_armor: "armor/blue_chestplate.png",
      scout_armor: "armor/hood.png",
      rune_plate: "armor/dark_cloak.png",
      storm_guard: "armor/red_cloak.png",
      dragon_scale: "armor/blue_cloak.png",
      void_aegis: "armor/lion_shield.png",
      iron_helm: "armor/iron_helmet.png",
      abyss_helm: "armor/dark_helmet.png",
      swift_boots: "armor/boots.png",
      warrior_ring: "consumables/gold_ring.png",
      abyss_ring: "consumables/ruby_ring.png",
      old_amulet: "consumables/sapphire_ring.png",
      abyss_artifact: "consumables/ancient_tome.png",
      winter_sabre: "weapons/violet_sword.png",
      winter_guard_armor: "armor/blue_chestplate.png",
      blizzard_ring: "consumables/sapphire_ring.png",
      health_potion: "consumables/health_potion_red.png",
      abyss_crystal: "consumables/crystal_violet.png",
      tower_shield: "armor/tower_shield.svg",
      guardian_shield: "armor/guardian_shield.svg",
      scout_gloves: "armor/scout_gloves.svg",
      titan_gauntlets: "armor/titan_gauntlets.svg",
      void_boots: "armor/void_boots.svg",
      heart_amulet: "consumables/heart_amulet.svg",
      scrap_metal: "materials/scrap_metal.svg",
      beast_hide: "materials/beast_hide.svg"
    };
    return exact[id] || null;
  }

  function locationPropAsset(location) {
    const id = String(location && location.id || "").toLowerCase();
    const props = {
      ashen_village: "props/merchant_stall.png",
      whispering_forest: "props/campfire.png",
      sunken_archive: "props/ancient_gate.png",
      black_marsh: "props/stone_well.png",
      forgotten_cemetery: "props/iron_chest.png",
      old_observatory: "props/blue_crystal.png",
      king_sarcophagus: "props/gold_chest.png",
      sunfractured_keep: "props/ancient_gate.png",
      northwatch_pass: "props/campfire.png",
      drowned_harbor: "props/wooden_barrel.png",
      witness_vault: "props/treasure_pile.png",
      nameless_gallery: "props/ritual_circle.png",
      ash_mirror_trap: "props/magic_portal.png"
    };
    return props[id] || null;
  }

  function locationAsset(location, region) {
    const id = String(location && location.id || "").toLowerCase();
    const name = String(location && location.name || "").trim().toLowerCase();
    const locationAssets = {
      ashen_village: "locations/ashen_village.svg",
      whispering_forest: "locations/whispering_forest.svg",
      sunken_archive: "locations/sunken_archive.svg",
      black_marsh: "locations/black_swamp.svg",
      forgotten_cemetery: "locations/nameless_graveyard.svg",
      old_observatory: "locations/old_observatory.svg",
      king_sarcophagus: "locations/kings_crypt.svg",
      sunfractured_keep: "locations/sunfractured_keep.svg",
      northwatch_pass: "locations/northern_watch_pass.svg",
      drowned_harbor: "locations/sunken_harbor.svg",
      witness_vault: "locations/underground_prison.png",
      nameless_gallery: "locations/cathedral.png",
      ash_mirror_trap: "locations/crystal_cavern.png",
      last_standard_bearer: "locations/old_shrines_lands.svg"
    };
    const nameAssets = {
      "пепельная деревня": "locations/ashen_village.svg",
      "шепчущий лес": "locations/whispering_forest.svg",
      "затонувший архив": "locations/sunken_archive.svg",
      "чёрное болото": "locations/black_swamp.svg",
      "черное болото": "locations/black_swamp.svg",
      "кладбище безымянных": "locations/nameless_graveyard.svg",
      "старая обсерватория": "locations/old_observatory.svg",
      "склеп королей": "locations/kings_crypt.svg",
      "крепость расколотого солнца": "locations/sunfractured_keep.svg",
      "северный дозорный перевал": "locations/northern_watch_pass.svg",
      "затонувшая гавань": "locations/sunken_harbor.svg",
      "хранилище свидетеля": "locations/underground_prison.png",
      "галерея без имён": "locations/cathedral.png",
      "галерея без имен": "locations/cathedral.png",
      "зеркальная ловушка": "locations/crystal_cavern.png",
      "пепельные земли": "locations/fallen_eydras_ashlands.svg",
      "топи забвения": "locations/swamps.svg",
      "рубеж расколотого солнца": "locations/split_sun_frontier.svg",
      "северные пустоши": "locations/northern_wastes.svg",
      "затонувшее побережье": "locations/sunken_coast.svg",
      "выжженные плато": "locations/scorched_plateaus.svg",
      "ледяные карнизы": "locations/ice_ledges_unique.svg",
      "холодные рубежи": "locations/cold_frontiers.svg",
      "затопленные низины": "locations/flooded_lowlands.svg",
      "земли старых святынь": "locations/old_shrines_lands.svg",
      "мёртвые поля": "locations/dead_fields.svg",
      "мертвые поля": "locations/dead_fields.svg",
      "разбитое нагорье": "locations/broken_highlands.svg",
      "пепельная деревня": "locations/ashen_village.svg",
      "серая пустошь": "locations/grey_ash_wastes.svg",
      "сумрачная чаща": "locations/gloamwood_thicket.svg",
      "кристальная пещера": "locations/crystal_cavern_unique.svg",
      "пещера кристаллов": "locations/crystal_cavern_unique.svg",
      "шепчущий лес": "locations/whispering_forest.svg",
      "шёпотная чаща": "locations/whispering_grove.svg",
      "шепотная чаща": "locations/whispering_grove.svg",
      "поля забытых святынь": "locations/forgotten_shrines_fields.svg",
      "корневые топи": "locations/rootbound_marsh.svg",
      "кипящие трясины": "locations/boiling_mire.svg",
      "острова мёртвого лотоса": "locations/dead_lotus_islands.svg",
      "острова мертвого лотоса": "locations/dead_lotus_islands.svg",
      "поля сломанных машин": "locations/broken_machinery_fields.svg",
      "пески расколотого света": "locations/shattered_light_sands.svg",
      "ине́йные пустоши": "locations/frostbitten_wastes.svg",
      "инейные пустоши": "locations/frostbitten_wastes.svg",
      "ночи синего пламени": "locations/blue_flame_nights.svg",
      "приливные руины": "locations/tidal_ruins.svg",
      "берег чёрных раковин": "locations/black_shell_shore.svg",
      "берег черных раковин": "locations/black_shell_shore.svg",
      "кладбище кораблей": "locations/ship_graveyard.svg",
      "затонувшая гавань": "locations/sunken_harbor.svg",
      "пепельные земли": "locations/fallen_eydras_ashlands.svg",
      "топи забвения": "locations/swamps.svg"
    };
    const regionAssets = {
      ashen_reach: "locations/fallen_eydras_ashlands.svg",
      forgotten_mires: "locations/rootbound_marsh.svg",
      sunfractured_frontier: "locations/split_sun_frontier.svg",
      northern_wastes: "locations/northern_wastes.svg",
      drowned_coast: "locations/sunken_coast.svg"
    };
    return locationAssets[id] || nameAssets[name] ||
      regionAssets[String(region && region.id || id).toLowerCase()] ||
      regionAssets[id] || "locations/ashen_plain.svg";
  }

  function enemyAsset(enemy) {
    const name = String(enemy && (enemy.name || enemy.id) || "").toLowerCase();
    // Boss-specific artwork uses the existing full-size PNG assets.
    if (name.includes("сердце зимы") || name.includes("первородный холод")) return "enemies/ice_wraith.png";
    if (name.includes("executioner") || name.includes("палач")) return "enemies/abyss_lord.png";
    if (name.includes("ancient_dragon") || name.includes("dragon") || name.includes("дракон") || name.includes("winged")) return "enemies/winged_demon.png";
    if (name.includes("king_of_ash") || name.includes("king") || name.includes("король праха") || name.includes("король_праха")) return "enemies/fire_demon.png";
    if (name.includes("wolf") || name.includes("волк")) return "enemies/shadow_wolf.png";
    if (name.includes("spider") || name.includes("паук")) return "enemies/abyss_spider.png";
    if (name.includes("skeleton") || name.includes("скелет") || name.includes("умертв") || name.includes("костян")) return "enemies/skeleton_warrior.png";
    if (name.includes("orc") || name.includes("орк")) return "enemies/orc_raider.png";
    if (name.includes("golem") || name.includes("голем") || name.includes("болотн") || name.includes("страж")) return "enemies/stone_golem.png";
    if (name.includes("ice") || name.includes("лед") || name.includes("туман") || name.includes("душ")) return "enemies/ice_wraith.png";
    if (name.includes("mage") || name.includes("маг") || name.includes("жрец") || name.includes("пепл")) return "enemies/dark_mage.png";
    if (name.includes("demon") || name.includes("демон")) return "enemies/fire_demon.png";
    if (name.includes("abyss") || name.includes("безд")) return "enemies/abyss_lord.png";
    return enemy && enemy.boss ? "enemies/abyss_lord.png" : "enemies/dark_mage.png";
  }

  function itemIcon(type) {
    return ({ weapon: "⚔", armor: "⛨", consumable: "✚" })[type] || "◇";
  }

  function renderInventory(container) {
    const filters = [
      ["all", "ВСЁ"], ["material", "МАТЕРИАЛЫ"], ["weapon", "ОРУЖИЕ"],
      ["armor", "БРОНЯ"], ["consumable", "РАСХОДНИКИ"]
    ];
    const toolbar = element("div", "inventory-filters");
    filters.forEach(([key, label]) => {
      const button = element("button", "inventory-filter-button" + (state.inventoryFilter === key ? " active" : ""), label);
      button.type = "button";
      button.addEventListener("click", () => { state.inventoryFilter = key; renderTab("inventory"); });
      toolbar.append(button);
    });

    const equippedPanel = element("div", "equipment-overview");
    equippedPanel.append(element("div", "equipment-overview-title", "АКТИВНОЕ СНАРЯЖЕНИЕ"));
    const slots = [
      ["weapon", "⚔ ОРУЖИЕ"], ["armor", "⛨ БРОНЯ"], ["helmet", "⛑ ШЛЕМ"],
      ["shield", "🛡 ЩИТ"], ["gloves", "🧤 ПЕРЧАТКИ"], ["boots", "🥾 САПОГИ"],
      ["ring", "💍 КОЛЬЦО"], ["amulet", "📿 АМУЛЕТ"], ["artifact", "🔮 АРТЕФАКТ"]
    ];
    slots.forEach(([type, label]) => {
      const current = state.inventory.find((item) => item.type === type && item.equipped);
      const slot = element("div", "equipment-slot");
      const details = element("div", "equipment-slot-copy");
      details.append(element("span", "", label));
      details.append(element("strong", "", current ? displayItemName(current.name) : "Пусто"));
      if (current) {
        const stats = [];
        if (current.damage) stats.push("Урон +" + current.damage);
        if (current.armor) stats.push("Защита +" + current.armor);
        if (current.crit_chance) stats.push("Крит +" + Math.round(current.crit_chance * 100) + "%");
        if (current.lifesteal) stats.push("Вампиризм " + Math.round(current.lifesteal * 100) + "%");
        if (current.dodge_chance) stats.push("Уклонение +" + Math.round(current.dodge_chance * 100) + "%");
        details.append(element("small", "", (stats.join(" · ") || current.rarity_label) + (current.upgrade_level ? " · УС. " + current.upgrade_level : "")));
      } else details.append(element("small", "", "Слот свободен"));
      slot.append(details, element("span", "equipment-slot-mark", current ? "✓" : "—"));
      equippedPanel.append(slot);
    });

    const visibleItems = state.inventoryFilter === "all" ? state.inventory : state.inventory.filter((item) => item.type === state.inventoryFilter);
    const totalQuantity = visibleItems.reduce((sum, item) => sum + (Number(item.quantity) || 0), 0);
    const summary = element("div", "inventory-summary", "ПРЕДМЕТОВ: " + totalQuantity);
    const list = element("div", "item-list");
    if (!visibleItems.length) list.append(element("div", "battle-empty", state.inventory.length ? "В этой категории пока нет предметов." : "Инвентарь пока пуст."));
    visibleItems.forEach((item) => {
      const row = element("div", "item-row rarity-row rarity-" + (item.rarity || "common"));
      const itemImage = itemAsset(item);
      if (itemImage) row.append(gameImage(itemImage, "item-icon-image", item.name));
      else row.append(element("div", "item-icon-placeholder", ""));
      const copy = element("div", "item-copy");
      copy.append(element("strong", "", displayItemName(item.name)));
      copy.append(element("span", "rarity-label rarity-label-" + (item.rarity || "common"), item.rarity_label || "ОБЫЧНЫЙ"));
      if (item.upgrade_level > 0) copy.append(element("span", "skill-status", "✦ УСИЛЕНИЕ " + item.upgrade_level + "/3"));
      const traits = [];
      if (item.damage !== null) traits.push("Урон +" + item.damage);
      if (item.armor !== null) traits.push("Защита +" + item.armor);
      if (item.heal !== null) traits.push("Лечение " + item.heal + " HP");
      if (item.crit_chance) traits.push("Крит +" + Math.round(item.crit_chance * 100) + "%");
      if (item.lifesteal) traits.push("Вампиризм " + Math.round(item.lifesteal * 100) + "%");
      if (item.dodge_chance) traits.push("Уклонение +" + Math.round(item.dodge_chance * 100) + "%");
      copy.append(element("small", "", traits.join(" · ") || (item.type === "material" ? "Материал для крафта и улучшений" : item.type)));
      row.append(copy);
      row.append(element("span", "item-qty", "×" + item.quantity));

      if (item.type === "consumable" && item.id === "health_potion") {
        const action = element("button", "item-action-button", "ИСПОЛЬЗОВАТЬ");
        action.type = "button";
        action.addEventListener("click", () => useInventoryItem(item.id, action));
        row.append(action);
      } else if (slots.some(([type]) => type === item.type)) {
        const action = element("button", "item-action-button", item.equipped ? "НАДЕТО" : "ЭКИПИРОВАТЬ");
        action.type = "button";
        action.disabled = !!item.equipped;
        if (!item.equipped) action.addEventListener("click", () => changeEquipment("equip", item.id, action));
        row.append(action);
      } else if (item.type === "material") {
        const action = element("button", "item-action-button secondary", "К МАСТЕРСКОЙ");
        action.type = "button";
        action.addEventListener("click", () => { state.tab = "crafting"; renderTab("crafting"); });
        row.append(action);
      }
      list.append(row);
    });
    const unequip = element("button", "item-action-button secondary", "СНЯТЬ ВСЁ СНАРЯЖЕНИЕ");
    unequip.type = "button";
    unequip.addEventListener("click", () => changeEquipment("unequip", null, unequip));
    container.append(toolbar, equippedPanel, summary, unequip, list);
  }

  async function useInventoryItem(item, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/inventory/use", { method: "POST", body: { item } });
      state.inventory = result.items;
      if (result.player) state.me.player = result.player;
      const notice = element("p", "battle-meta", "💊 Зелье использовано. Восстановлено " + result.healed + " HP.");
      renderTab("inventory");
      $("section-content").prepend(notice);
    } catch (error) {
      const messages = {
        full_hp: "Здоровье уже полное — зелье не потрачено.",
        no_potion: "В рюкзаке больше нет этого зелья.",
        in_battle: "Во время боя используй боевую кнопку «Зелье»."
      };
      const notice = element("p", "battle-meta", messages[error.message] || "Не удалось использовать предмет. Обнови рюкзак и попробуй снова.");
      $("section-content").prepend(notice);
      button.disabled = false;
    }
  }

  function renderShop(container) {
    const intro = element("p", "battle-meta", "Лавка Бездны · Покупка и продажа используют общий баланс Telegram-игры.");
    container.append(intro);
    const balance = element("div", "shop-balance");
    balance.append(element("span", "", "ТВОИ КРЕДИТЫ"), element("strong", "", state.me.player.credits.toLocaleString("ru-RU") + " ◈"));
    container.append(balance);
    const list = element("div", "item-list");
    state.shop.forEach((item) => {
      const row = element("div", "item-row rarity-row rarity-" + (item.rarity || "common"));
      const itemImage = itemAsset(item);
      if (itemImage) row.append(gameImage(itemImage, "item-icon-image", item.name));
      else row.append(element("div", "item-icon", itemIcon(item.type)));
      const copy = element("div", "item-copy");
      copy.append(element("strong", "", displayItemName(item.name)));
      copy.append(element("span", "rarity-label rarity-label-" + (item.rarity || "common"), item.rarity_label || "ОБЫЧНЫЙ"));
      const traits = [];
      if (item.damage !== null) traits.push("Урон +" + item.damage);
      if (item.armor !== null) traits.push("Защита +" + item.armor);
      if (item.heal !== null) traits.push("Лечение " + item.heal + " HP");
      if (item.crit_chance) traits.push("Крит +" + Math.round(item.crit_chance * 100) + "%");
      if (item.lifesteal) traits.push("Вампиризм " + Math.round(item.lifesteal * 100) + "%");
      if (item.dodge_chance) traits.push("Уклонение +" + Math.round(item.dodge_chance * 100) + "%");
      traits.push("В наличии: " + item.owned);
      copy.append(element("small", "", traits.join(" · ")));
      row.append(copy);
      const actions = element("div", "shop-actions");
      const alreadyOwned = item.owned > 0 && item.id !== "health_potion";
      const buy = element(
        "button",
        alreadyOwned ? "item-action-button secondary" : "item-action-button",
        alreadyOwned ? "УЖЕ В РЮКЗАКЕ" : "КУПИТЬ · " + item.price
      );
      buy.type = "button";
      buy.disabled = alreadyOwned;
      if (!alreadyOwned) {
        buy.addEventListener("click", () => shopAction("buy", item.id, buy));
      }
      actions.append(buy);
      if (item.owned > 0) {
        const sell = element("button", "item-action-button secondary", "ПРОДАТЬ · " + item.sell_price);
        sell.type = "button";
        sell.addEventListener("click", () => shopAction("sell", item.id, sell));
        actions.append(sell);
      }
      row.append(actions);
      list.append(row);
    });
    container.append(list);
  }

  function startNewYearFireworks() {
    const key = "nexus-new-year-fireworks-2027";
    try {
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, "shown");
    } catch (_) {}
    const overlay = element("div", "new-year-fireworks-overlay");
    overlay.setAttribute("role", "status");
    overlay.setAttribute("aria-live", "polite");
    const canvas = document.createElement("canvas");
    canvas.className = "new-year-fireworks-canvas";
    overlay.append(canvas,
      element("div", "new-year-fireworks-title", "С НОВЫМ 2027 ГОДОМ!"),
      element("div", "new-year-fireworks-subtitle", "ПУСТЬ БЕЗДНА ПРИНЕСЁТ ТЕБЕ НОВЫЕ ПОБЕДЫ"));
    document.body.append(overlay);
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { window.setTimeout(() => overlay.remove(), 5000); return; }
    const ctx = canvas.getContext("2d");
    if (!ctx) { window.setTimeout(() => overlay.remove(), 5000); return; }
    let width = 0, height = 0, frame = 0;
    const particles = [];
    const colors = ["#f6d58a", "#8edcff", "#ffffff", "#d5a7ff", "#ff9f9f"];
    const resize = () => {
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth; height = window.innerHeight;
      canvas.width = Math.floor(width * ratio); canvas.height = Math.floor(height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    };
    const burst = () => {
      const x = width * (0.12 + Math.random() * 0.76);
      const y = height * (0.12 + Math.random() * 0.43);
      const color = colors[Math.floor(Math.random() * colors.length)];
      const count = 42 + Math.floor(Math.random() * 24);
      for (let i = 0; i < count; i++) {
        const angle = Math.PI * 2 * i / count, speed = 1.1 + Math.random() * 3.2;
        particles.push({x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
          life: 65 + Math.random() * 35, color, size: 1 + Math.random() * 2.2});
      }
    };
    resize(); window.addEventListener("resize", resize);
    const started = performance.now(); let nextBurst = started;
    const draw = (now) => {
      const elapsed = now - started;
      ctx.clearRect(0, 0, width, height);
      if (elapsed < 18000 && now >= nextBurst) {
        burst(); if (Math.random() > 0.35) burst(); nextBurst = now + 520;
      }
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i]; p.x += p.vx; p.y += p.vy; p.vy += 0.035;
        p.vx *= 0.992; p.vy *= 0.992; p.life -= 1;
        if (p.life <= 0) { particles.splice(i, 1); continue; }
        ctx.globalAlpha = Math.min(1, p.life / 24); ctx.fillStyle = p.color;
        ctx.shadowBlur = 12; ctx.shadowColor = p.color;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2); ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (elapsed < 25000 || particles.length) frame = requestAnimationFrame(draw);
      else { window.removeEventListener("resize", resize); overlay.remove(); }
    };
    frame = requestAnimationFrame(draw);
    window.setTimeout(() => {
      if (frame) cancelAnimationFrame(frame);
      window.removeEventListener("resize", resize); overlay.remove();
    }, 30000);
  }

  let newYearWatchTimer = null;
  let newYearWatchInFlight = false;

  async function checkNewYearWindow() {
    if (!state.initialized || document.visibilityState === "hidden" || newYearWatchInFlight) return;
    newYearWatchInFlight = true;
    try {
      const world = await api("/api/v1/world");
      state.world = world;
      if (world.new_year_event && world.new_year_event.active) {
        startNewYearFireworks();
        if (state.tab === "world") renderTab("world");
      }
    } catch (_) {
      // The watcher is best-effort and must never interrupt the game UI.
    } finally {
      newYearWatchInFlight = false;
    }
  }

  function startNewYearWatcher() {
    if (newYearWatchTimer !== null || !tg || !tg.initData) return;
    newYearWatchTimer = window.setInterval(checkNewYearWindow, 8000);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") checkNewYearWindow();
    });
    checkNewYearWindow();
  }

  function renderWorld(container) {
    const world = state.world;
    const card = element("div", "location-card");
    card.append(gameImage(locationAsset(world.location, world.region), "location-art", world.location.name));
    const landmarkProp = locationPropAsset(world.location);
    if (landmarkProp) {
      card.append(gameImage(landmarkProp, "location-prop-art", "Объект локации: " + world.location.name));
    }
    card.append(element("h3", "", world.location.name));
    card.append(element("p", "", world.location.description));
    if (world.discovery) {
      const discovery = element("div", "story-panel world-event-panel world-discovery-panel");
      discovery.append(element("div", "eyebrow", "НАЙДЕННАЯ НАХОДКА · " + (world.discovery.loot_tier_label || "").toUpperCase()));
      discovery.append(gameImage(world.discovery.image, "event-prop-art", world.discovery.container));
      discovery.append(element("h3", "", world.discovery.container));
      discovery.append(element("p", "story-narrative", world.discovery.description));
      const loot = element("div", "discovery-loot-list");
      (world.discovery.loot || []).forEach((drop) => {
        const row = element("div", "discovery-loot-row");
        const dropCopy = element("span", "discovery-loot-copy");
        dropCopy.append(element("span", "", displayItemName(drop.name)));
        dropCopy.append(element("small", "rarity-label rarity-label-" + (drop.rarity || "common"), drop.rarity_label || "ОБЫЧНЫЙ"));
        row.append(dropCopy);
        row.append(element("strong", "", "×" + drop.quantity));
        loot.append(row);
      });
      discovery.append(loot);
      card.append(discovery);
    }
    card.append(element("div", "coordinates", "КООРДИНАТЫ  " + world.position.x + " : " + world.position.y));
    if (world.region) {
      card.append(element("div", "coordinates", "РЕГИОН · " + world.region.name.toUpperCase() +
        " · УГРОЗА: " + world.region.threat_label.toUpperCase()));
      const condition = world.region.world_state;
      if (condition) {
        card.append(element("div", "coordinates", "СОСТОЯНИЕ МИРА · " + condition.name.toUpperCase()));
        card.append(element("p", "battle-meta", condition.description));
        if (condition.event_active_here) {
          card.append(element("p", "skill-status", "ОБЩИЙ ПРОГРЕСС РЕГИОНА · " + condition.progress_percent + "%"));
        }
        const effects = [];
        if (condition.hazard_delta) effects.push("опасные встречи " + (condition.hazard_delta > 0 ? "+" : "") + condition.hazard_delta + " п.п.");
        if (condition.loot_bonus_percent) effects.push("ценность находок +" + condition.loot_bonus_percent + "%");
        if (effects.length) card.append(element("small", "battle-meta", "ВЛИЯНИЕ НА ИССЛЕДОВАНИЕ · " + effects.join(" · ")));
      }
      const control = world.region.territory_control;
      if (control && control.controlled) {
        card.append(element("p", "skill-status", "ТЕРРИТОРИЯ ПОД ЗАЩИТОЙ ГИЛЬДИИ"));
        card.append(element("small", "battle-meta", "Влияние контроля · опасные встречи −5 п.п. · ценность находок +5%"));
      }
    }
    const regionPanel = element("div", "region-list");
    regionPanel.append(element("div", "quick-actions-heading", "ОБЛАСТИ ЭЙДРАСА"));
    (world.regions || []).forEach((region) => {
      const row = element("article", "quest-row region-row" +
        (region.current ? " region-current" : "") + (!region.unlocked ? " region-locked" : ""));
      row.append(gameImage(locationAsset(region), "region-art", region.name));
      const copy = element("div", "quest-copy");
      copy.append(element("strong", "", region.name));
      copy.append(element("small", "", "Угроза: " + region.threat_label +
        " · Рекомендуемый уровень: " + region.recommended_level));
      copy.append(element("small", "", region.current ? "Ты находишься здесь." :
        (region.unlocked ? (region.discovered ? "Область открыта и уже посещена." : "Область открыта для путешествия.") : region.unlock_hint)));
      row.append(copy);
      regionPanel.append(row);
    });
    const controls = element("div", "world-controls");
    const directions = [
      ["north", "↑", "Север"],
      ["west", "←", "Запад"],
      ["east", "→", "Восток"],
      ["south", "↓", "Юг"]
    ];
    directions.forEach(([direction, symbol, label]) => {
      const button = element("button", "world-move-button", symbol + "  " + label);
      button.type = "button";
      button.addEventListener("click", () => moveWorld(direction, button));
      controls.append(button);
    });
    container.append(card, regionPanel, controls);
    const player = state.me && state.me.player;
    const health = player
      ? element("div", "battle-meta", "ЗДОРОВЬЕ  " + (player.current_hp ?? player.hp) + " / " + player.hp + " HP")
      : null;
    if (health) container.append(health);
    const actions = element("div", "world-actions");
    if (world.position.x === 0 && world.position.y === 0) {
      const rest = element("button", "item-action-button secondary", "🩹 ЛЕЧЕНИЕ · 20 КРЕДИТОВ · ДО 40 HP");
      rest.type = "button";
      rest.addEventListener("click", () => worldAction("rest", rest));
      actions.append(rest);
    }
    const eventPending = Boolean(world.event_pending);
    const explore = element("button", "world-explore-button",
      eventPending ? "⏳ СОБЫТИЕ ОЖИДАЕТ РЕШЕНИЯ" : "🧭 ИССЛЕДОВАТЬ МИР");
    explore.type = "button";
    explore.disabled = eventPending;
    explore.addEventListener("click", () => worldAction("event", explore));
    const search = element("button", "item-action-button secondary",
      world.searched ? "МЕСТНОСТЬ УЖЕ ОБЫСКАНА" : "🔎 ОБЫСКАТЬ МЕСТНОСТЬ");
    search.type = "button";
    search.disabled = Boolean(world.searched);
    search.addEventListener("click", () => worldAction("search", search));
    actions.append(explore, search);
    const winter = world.winter_sanctuary;
    if (winter && (winter.active || (winter.completion_grace && winter.quest &&
        ((winter.quest.started && !winter.quest.done) ||
         (winter.quest.done && winter.campaign && winter.campaign.next && winter.campaign.next.started))))) {
      const winterPanel = element("div", "story-panel world-event-panel");
      winterPanel.append(element("div", "eyebrow", "WINTER OF ABYSS"));
      winterPanel.append(element("h3", "", "❄️ Затерянное зимнее святилище"));
      if (winter.done) {
        winterPanel.append(element("p", "story-narrative", "Древний маяк снова горит. Святилище сохранило память о твоём выборе."));
      } else if (winter.pending) {
        winterPanel.append(element("p", "story-narrative", winter.message));
        const winterChoices = element("div", "story-choices");
        (winter.choices || []).forEach((choice) => {
          const choose = element("button", "story-choice-button", choice.label);
          choose.type = "button";
          choose.addEventListener("click", () => worldAction("winter_resolve", choose, choice.id));
          winterChoices.append(choose);
        });
        winterPanel.append(winterChoices);
      } else {
        winterPanel.append(element("p", "story-narrative", "За погребённой аркой мерцает древний маяк. Исследуй святилище, пока зимняя магия не исчезла."));
        const enterWinter = element("button", "world-explore-button", "❄️ ИССЛЕДОВАТЬ СВЯТИЛИЩЕ");
        enterWinter.type = "button";
        enterWinter.addEventListener("click", () => worldAction("winter_enter", enterWinter));
        winterPanel.append(enterWinter);
      }
      actions.append(winterPanel);
      if (winter.done && winter.quest) {
        const questPanel = element("div", "story-panel world-event-panel");
        questPanel.append(element("div", "eyebrow", "ЗИМНЕЕ ПОРУЧЕНИЕ"));
        questPanel.append(element("h3", "", "📜 Следы ледяного дозора"));
        if (winter.quest.done) {
          questPanel.append(element("p", "story-narrative", "Два сигнальных знака восстановлены. На карте проявился след источника ледяной бури."));
        } else if (!winter.quest.started) {
          questPanel.append(element("p", "story-narrative", "Пробудившийся маяк открыл старую карту дозора. Прими поручение, чтобы восстановить два сигнальных знака."));
          const accept = element("button", "world-explore-button", "📜 ПРИНЯТЬ ЗАДАНИЕ");
          accept.type = "button";
          accept.addEventListener("click", () => worldAction("winter_quest_start", accept));
          questPanel.append(accept);
        } else {
          questPanel.append(element("p", "story-narrative", "Найди сигналы на координатах (0, −4) и (1, −4), затем вернись к маяку."));
          questPanel.append(element("p", "story-narrative", `Северный знак: ${winter.quest.north_signal ? "найден" : "не найден"} · Ледяная тропа: ${winter.quest.trail_signal ? "найдена" : "не найдена"}`));
          if (winter.quest.ready) {
            const turnin = element("button", "world-explore-button", "🎁 ПЕРЕДАТЬ НАЙДЕННЫЕ СИГНАЛЫ");
            turnin.type = "button";
            turnin.addEventListener("click", () => worldAction("winter_quest_turnin", turnin));
            questPanel.append(turnin);
          }
        }
        actions.append(questPanel);
        if (winter.quest.done && winter.campaign) {
          const campaignPanel = element("div", "story-panel world-event-panel");
          campaignPanel.append(element("div", "eyebrow", "14-ДНЕВНАЯ ЗИМНЯЯ КАМПАНИЯ"));
          campaignPanel.append(element("h3", "", "❄️ Путь к сердцу бури"));
          campaignPanel.append(element("p", "story-narrative",
            "Пройдено глав: " + winter.campaign.completed + " / 14 · Открыто по календарю: " + winter.campaign.unlocked + " / 14"));
          if (winter.campaign.done) {
            campaignPanel.append(element("p", "story-narrative", "Все четырнадцать глав завершены. Источник бури запечатан, но последнее видение предупреждает о пробуждении чего-то за ледяной завесой."));
          } else if (!winter.campaign.next) {
            campaignPanel.append(element("p", "story-narrative", "Следующая глава откроется в свой день. Пропущенные главы останутся доступными."));
          } else {
            const chapter = winter.campaign.next;
            campaignPanel.append(element("h3", "", "Глава " + chapter.day + " / 14 · " + chapter.title));
            campaignPanel.append(element("p", "story-narrative", chapter.story));
            campaignPanel.append(element("p", "story-narrative", chapter.task));
            campaignPanel.append(element("p", "story-narrative", "Цель: (" + chapter.x + ", " + chapter.y + ")"));
            if (!chapter.started) {
              campaignPanel.append(element("p", "story-narrative", "Прими главу, чтобы начать это поручение. На 15 января новые главы уже не принимаются."));
              const begin = element("button", "world-explore-button", "📜 НАЧАТЬ ГЛАВУ");
              begin.type = "button";
              begin.addEventListener("click", () => worldAction("winter_chapter_start", begin));
              campaignPanel.append(begin);
            } else if (chapter.day === 14 && !chapter.boss_defeated) {
              campaignPanel.append(element("p", "story-narrative",
                "Финальное испытание: доберись до координат (1, −8), исследуй зал и победи Сердце зимы. Только после победы можно получить награду последней главы."));
            } else if (chapter.location_found) {
              const claim = element("button", "world-explore-button", "🎁 ЗАВЕРШИТЬ ГЛАВУ И ПОЛУЧИТЬ НАГРАДУ");
              claim.type = "button";
              claim.addEventListener("click", () => worldAction("winter_chapter", claim));
              campaignPanel.append(claim);
            } else {
              campaignPanel.append(element("p", "story-narrative", "Сначала доберись до указанной точки и осмотри местность. Затем вернись к маяку."));
            }
          }
          actions.append(campaignPanel);
        }
      }
    }
    const newYearEvent = world.new_year_event;
    if (newYearEvent && newYearEvent.active) {
      startNewYearFireworks();
      const midnightPanel = element("div", "story-panel world-event-panel");
      midnightPanel.append(element("div", "eyebrow", "ТОЛЬКО В НОВОГОДНЮЮ ПОЛНОЧЬ"));
      midnightPanel.append(element("h3", "", "🔔 Полночь над Бездной"));
      midnightPanel.append(element("p", "story-narrative",
        "Древний колокол пробудился. Праздничный алтарь открыт до 00:30 по твоему местному времени. Успей встретить Новый год у маяка!"));
      if (newYearEvent.claimed) {
        midnightPanel.append(element("p", "story-narrative", "🎁 Твой новогодний подарок уже получен. Пусть новый год будет полон открытий!"));
      } else {
        const scene = element("button", "world-explore-button", "🔔 УСЛЫШАТЬ ДВЕНАДЦАТЬ УДАРОВ");
        scene.type = "button";
        scene.addEventListener("click", () => worldAction("new_year_scene", scene));
        midnightPanel.append(scene);
        const claim = element("button", "world-explore-button", "🎁 ПРИКОСНУТЬСЯ К ПРАЗДНИЧНОМУ АЛТАРЮ");
        claim.type = "button";
        claim.addEventListener("click", () => worldAction("new_year_claim", claim));
        midnightPanel.append(claim);
      }
      actions.append(midnightPanel);
    }
    const winterMerchant = world.winter_merchant;
    if (winterMerchant) {
      const merchantPanel = element("div", "story-panel world-event-panel");
      merchantPanel.append(element("div", "eyebrow", "ЗИМНИЙ ТОРГОВЕЦ"));
      merchantPanel.append(element("h3", "", "🧙 Хранитель припасов"));
      merchantPanel.append(element("p", "story-narrative",
        "У старого маяка можно обменять снежные осколки на снаряжение и припасы. Твой запас: ❄️ " +
        winterMerchant.shards + ". Магазин открыт до 15 января включительно."));
      (winterMerchant.items || []).forEach((item) => {
        const row = element("div", "item-row rarity-row rarity-" + (item.rarity || "common"));
        const imagePath = itemAsset(item);
        if (imagePath) row.append(gameImage(imagePath, "item-icon-image", item.name));
        else row.append(element("div", "item-icon", item.type === "consumable" ? "✚" : "❄"));
        const copy = element("div", "item-copy");
        copy.append(element("strong", "", displayItemName(item.name)));
        copy.append(element("span", "rarity-label rarity-label-" + (item.rarity || "common"),
          item.rarity_label || "ОБЫЧНЫЙ"));
        const stats = [];
        if (item.damage) stats.push("Урон +" + item.damage);
        if (item.armor) stats.push("Защита +" + item.armor);
        if (item.crit_chance) stats.push("Крит +" + Math.round(item.crit_chance * 100) + "%");
        if (item.dodge_chance) stats.push("Уклонение +" + Math.round(item.dodge_chance * 100) + "%");
        if (item.heal) stats.push("Лечение " + item.heal + " HP");
        if (item.owned) stats.push("В наличии: " + item.owned);
        copy.append(element("small", "", (stats.length ? stats.join(" · ") + " · " : "") + item.description));
        row.append(copy);
        const buy = element("button", "item-action-button",
          item.owned && item.id !== "health_potion" ? "УЖЕ ЕСТЬ" : "ОБМЕН · " + item.price + " ❄");
        buy.type = "button";
        buy.disabled = Boolean((item.owned && item.id !== "health_potion") || winterMerchant.shards < item.price);
        if (!buy.disabled) buy.addEventListener("click", () => worldAction("winter_trade", buy, item.id));
        row.append(buy);
        merchantPanel.append(row);
      });
      actions.append(merchantPanel);
    }
    const echoes = world.abyss_echoes;
    if (echoes && echoes.unlocked) {
      const echoesPanel = element("div", "story-panel world-event-panel");
      echoesPanel.append(element("div", "eyebrow", "CHRONICLES OF THE ABYSS"));
      echoesPanel.append(element("h3", "", "🔹 Эхо за пределами Бездны"));
      if (echoes.done) {
        echoesPanel.append(element("p", "story-narrative", "Первое свидетельство сохранено. След Последнего знаменосца теперь отмечен в журнале."));
      } else if (echoes.at_heart) {
        if (!echoes.started) {
          echoesPanel.append(element("p", "story-narrative", "После гибели Сердца зимы за ледяной стеной появился серебряный след. Он ведёт к неизвестному разлому."));
          const beginEchoes = element("button", "world-explore-button", "🔹 НАЧАТЬ НОВУЮ ГЛАВУ");
          beginEchoes.type = "button";
          beginEchoes.addEventListener("click", () => worldAction("echo_start", beginEchoes));
          echoesPanel.append(beginEchoes);
        } else if (echoes.choice) {
          echoesPanel.append(element("p", "story-narrative", "Свидетельство найдено. Вернись к разлому у Сердца зимы и передай его."));
          const reportEcho = element("button", "world-explore-button", "📜 ПЕРЕДАТЬ СВИДЕТЕЛЬСТВО");
          reportEcho.type = "button";
          reportEcho.addEventListener("click", () => worldAction("echo_turnin", reportEcho));
          echoesPanel.append(reportEcho);
        } else {
          echoesPanel.append(element("p", "story-narrative", "След ведёт на восток, к координатам (2, −8). Исследуй разлом и выбери, как поступить с голосом по ту сторону."));
        }
      } else if (echoes.at_rift && echoes.started) {
        if (!echoes.rift_found) {
          echoesPanel.append(element("p", "story-narrative", "Здесь находится разлом. Осмотри местность, чтобы открыть путь к свидетельству."));
        } else if (echoes.choice) {
          echoesPanel.append(element("p", "story-narrative", "Твой выбор сохранён. Возвращайся к Сердцу зимы (1, −8)."));
        } else {
          echoesPanel.append(element("p", "story-narrative", "В разломе звучит голос, а рядом мерцает древняя печать. Выбери, чему довериться."));
          (echoes.choices || []).forEach((choice) => {
            const chooseEcho = element("button", "story-choice-button", choice.label);
            chooseEcho.type = "button";
            chooseEcho.addEventListener("click", () => worldAction("echo_investigate", chooseEcho, choice.id));
            echoesPanel.append(chooseEcho);
          });
        }
      }
      actions.append(echoesPanel);
    }
    const bearer = world.last_bearer;
    if (bearer && bearer.unlocked) {
      const bearerPanel = element("div", "story-panel world-event-panel");
      bearerPanel.append(element("div", "eyebrow", "CHRONICLES OF THE ABYSS"));
      bearerPanel.append(element("h3", "", "🏴 Последний знаменосец"));
      if (bearer.done) {
        bearerPanel.append(element("p", "story-narrative", "Знак знаменосца сохранён. Его слова указывают на Внешний Порог — следующую тайну за пределами второй Башни."));
      } else if (bearer.at_heart) {
        if (!bearer.started) {
          bearerPanel.append(element("p", "story-narrative", "Осколок Эха показывает дорогу к одинокому рубежу. Там ждёт тот, кто видел закрытие Второй Башни."));
          const startBearer = element("button", "world-explore-button", "🏴 НАЙТИ ПОСЛЕДНЕГО ЗНАМЕНОСЦА");
          startBearer.type = "button";
          startBearer.addEventListener("click", () => worldAction("bearer_start", startBearer));
          bearerPanel.append(startBearer);
        } else if (bearer.choice) {
          bearerPanel.append(element("p", "story-narrative", "Ты услышал ответ знаменосца. Вернись к нему знак у Сердца зимы."));
          const reportBearer = element("button", "world-explore-button", "📜 ПЕРЕДАТЬ ЗНАК ЗНАМЕНОСЦА");
          reportBearer.type = "button";
          reportBearer.addEventListener("click", () => worldAction("bearer_turnin", reportBearer));
          bearerPanel.append(reportBearer);
        } else {
          bearerPanel.append(element("p", "story-narrative", "След ведёт к координатам (3, −8). Доберись до Последнего рубежа и осмотри местность."));
        }
      } else if (bearer.at_rendezvous && bearer.started) {
        if (!bearer.location_found) {
          bearerPanel.append(element("p", "story-narrative", "Здесь должен ждать Последний знаменосец. Осмотри местность, чтобы найти его след."));
        } else if (bearer.choice) {
          bearerPanel.append(element("p", "story-narrative", "Ответ знаменосца сохранён. Возвращайся к Сердцу зимы (1, −8), чтобы завершить главу."));
        } else {
          bearerPanel.append(element("p", "story-narrative", "Воин без герба назвался Последним знаменосцем. Выбери, о чём спросить его."));
          (bearer.choices || []).forEach((choice) => {
            const askBearer = element("button", "story-choice-button", choice.label);
            askBearer.type = "button";
            askBearer.addEventListener("click", () => worldAction("bearer_meet", askBearer, choice.id));
            bearerPanel.append(askBearer);
          });
        }
      }
      actions.append(bearerPanel);
    }
    const winterCampaign = world.winter_campaign;
    if ((world.winter_event_active || world.winter_event_completion_grace)
        && world.position.x === 1 && world.position.y === -8
        && winterCampaign && winterCampaign.next && winterCampaign.next.day === 14
        && winterCampaign.next.started && winterCampaign.next.location_found
        && !winterCampaign.next.boss_defeated) {
      const bossButton = element("button", "world-explore-button", "❄️ БРОСИТЬ ВЫЗОВ · СЕРДЦЕ ЗИМЫ");
      bossButton.type = "button";
      bossButton.addEventListener("click", () => worldAction("winter_boss", bossButton));
      actions.append(bossButton);
    }
    if (Number(state.player && state.player.curse_until || 0) > Math.floor(Date.now() / 1000)) {
      const curseButton = element("button", "item-action-button secondary", "🔮 СНЯТЬ ПРОКЛЯТИЕ · ПЕЧАТЬ");
      curseButton.type = "button";
      curseButton.addEventListener("click", () => worldAction("remove_curse", curseButton));
      actions.append(curseButton);
    }
    if (world.chest && !world.chest.done) {
      const missingKey = Boolean(world.chest.pending && world.chest.required_key && !world.chest.has_key);
      const chestButton = element("button", "item-action-button secondary",
        missingKey
          ? "🔒 НУЖЕН КЛЮЧ · " + (world.chest.required_key_name || "НЕИЗВЕСТЕН")
          : world.chest.pending
            ? (world.chest.id === "cursed" ? "🔮 ИСПОЛЬЗОВАТЬ ПЕЧАТЬ · ОТКРЫТЬ" : "🔓 ОТКРЫТЬ · " + world.chest.name.toUpperCase())
            : "🎁 ОБНАРУЖИТЬ · " + world.chest.name.toUpperCase());
      chestButton.type = "button";
      chestButton.disabled = missingKey;
      chestButton.addEventListener("click", () =>
        worldAction(world.chest.pending ? "open_chest" : "chest", chestButton));
      actions.append(chestButton);
      if (world.chest.pending && world.chest.required_key) {
        const riskButton = element("button", "item-action-button secondary", "⚠️ РИСКНУТЬ БЕЗ КЛЮЧА");
        riskButton.type = "button";
        riskButton.addEventListener("click", () => worldAction("force_open_chest", riskButton));
        actions.append(riskButton);
      }
    }
    const npcs = Array.isArray(world.npcs) ? world.npcs : (world.marta_available ? [{
      id: "marta", name: "Марта", icon: "🧓", status: world.marta_quest || "available"
    }] : []);
    npcs.forEach((npc) => {
      if (npc.kind === "dialogue") {
        actions.append(gameImage(npc.portrait || locationAsset(world.location, world.region), "npc-portrait", npc.name));
        actions.append(element("div", "quick-actions-heading", npc.name));
        if (npc.relationship) {
          actions.append(element("p", "battle-meta", "ОТНОШЕНИЕ · " + npc.relationship.label));
        }
        (npc.choices || []).forEach((topic) => {
          const button = element("button", "item-action-button secondary", "💬 " + topic.label);
          button.type = "button";
          button.addEventListener("click", () => worldAction("dialogue", button, npc.id + ":" + topic.id));
          actions.append(button);
        });
        return;
      }
      const labels = {
        available: "ПОГОВОРИТЬ",
        active: "ВЕРНУТЬСЯ",
        completed: "ЗАДАНИЕ ВЫПОЛНЕНО"
      };
      if (npc.portrait) {
        actions.append(gameImage(npc.portrait, "npc-portrait npc-quest-portrait", npc.name));
      }
      const button = element("button", "item-action-button secondary",
        labels[npc.status] + " · " + npc.name);
      button.type = "button";
      button.addEventListener("click", () => worldAction(npc.id, button, "offer"));
      actions.append(button);
    });
    container.append(actions);
    if (state.questOffer) {
      const offer = element("div", "story-panel world-event-panel");
      offer.append(element("div", "eyebrow", "РЕШЕНИЕ ПО ЗАДАНИЮ"));
      offer.append(gameImage(locationAsset(world.location, world.region), "location-art", world.location.name));
      const offerProp = locationPropAsset(world.location);
      if (offerProp) offer.append(gameImage(offerProp, "event-prop-art", "Иллюстрация события: " + world.location.name));
      offer.append(element("p", "story-narrative", state.questOffer.message));
      const choices = element("div", "story-choices");
      state.questOffer.choices.forEach((choice) => {
        const decision = element("button", "story-choice-button", choice.label);
        decision.type = "button";
        decision.addEventListener("click", () => worldAction(state.questOffer.action, decision, choice.id));
        choices.append(decision);
      });
      offer.append(choices);
      container.append(offer);
    }
    if (state.worldNotice) container.append(element("p", "battle-meta battle-notice", state.worldNotice));
    const pendingEvent = world.event_pending;
    if (pendingEvent) {
      const eventPanel = element("div", "story-panel world-event-panel");
      eventPanel.append(element("div", "eyebrow", pendingEvent.enemy_name
        ? "РЕГИОНАЛЬНЫЙ ПРОТИВНИК · " + (pendingEvent.region_name || "").toUpperCase()
        : "СОБЫТИЕ · " + (pendingEvent.region_name || "ЭЙДРАС").toUpperCase()));
      eventPanel.append(gameImage(
        pendingEvent.enemy_name
          ? enemyAsset({ name: pendingEvent.enemy_name, boss: Boolean(pendingEvent.boss || pendingEvent.enemy_is_boss) })
          : locationAsset(world.location, world.region),
        pendingEvent.enemy_name ? "battle-enemy-art" : "location-art",
        pendingEvent.enemy_name || world.location.name
      ));
      eventPanel.append(element("p", "story-narrative", pendingEvent.message));
      if (pendingEvent.loot_tier) {
        const tiers = { common: "Обычная добыча", uncommon: "Улучшенная добыча", rare: "Редкая добыча" };
        eventPanel.append(element("div", "coordinates", "КЛАСС НАХОДОК · " + (tiers[pendingEvent.loot_tier] || pendingEvent.loot_tier).toUpperCase()));
      }
      const choices = element("div", "story-choices");
      const eventChoices = Array.isArray(pendingEvent.choices) && pendingEvent.choices.length
        ? pendingEvent.choices
        : [{ id: null, label: "➡ " + pendingEvent.choice_label }];
      eventChoices.forEach((choice) => {
        const resolve = element("button", "story-choice-button", choice.label);
        resolve.type = "button";
        resolve.addEventListener("click", () => worldAction("resolve_event", resolve, choice.id));
        choices.append(resolve);
      });
      eventPanel.append(choices);
      container.append(eventPanel);
    }
  }

  function renderQuests(container) {
    const quests = state.quests.quests || [];
    const active = quests.filter((quest) => quest.status === "active");
    const available = quests.filter((quest) => quest.status === "available");
    const completed = quests.filter((quest) => quest.status === "completed");
    container.append(element("p", "battle-meta", "Выполнено: " + completed.length + " / " + quests.length +
      (active.length ? " · Активных поручений: " + active.length : "")));

    function addGroup(title, entries) {
      if (!entries.length) return;
      container.append(element("div", "quick-actions-heading quest-group-heading", title));
      const list = element("div", "quest-list");
      entries.forEach((quest) => {
        const row = element("article", "quest-row quest-card quest-" + quest.status);
        row.append(element("div", "item-icon", quest.icon || "▤"));
        const copy = element("div", "quest-copy");
        copy.append(element("strong", "", quest.title));
        copy.append(element("small", "", quest.category + " · " + (quest.difficulty_label || "Обычная") + " · " + quest.description));
        if (quest.stage_label) copy.append(element("small", "quest-stage", quest.stage_label));
        if (quest.objective) copy.append(element("small", "quest-objective", "Цель: " + quest.objective));
        if (quest.progress && quest.progress.total > 1) {
          const progress = element("div", "quest-progress");
          const bar = element("span");
          bar.style.width = Math.max(0, Math.min(100, quest.progress.current / quest.progress.total * 100)) + "%";
          progress.append(bar);
          copy.append(progress);
        }
        if (quest.reward) copy.append(element("small", "quest-reward", "Награда: " + quest.reward));
        row.append(copy);
        row.append(element("span", "pill", quest.status === "completed" ? "ЗАВЕРШЕНО" : (quest.status === "active" ? "АКТИВНО" : "ДОСТУПНО")));
        list.append(row);
      });
      container.append(list);
    }
    addGroup("АКТИВНЫЕ ПОРУЧЕНИЯ", active);
    addGroup("ДОСТУПНЫЕ ЗАДАНИЯ", available);
    addGroup("ЗАВЕРШЁННЫЕ", completed);
    container.append(element("p", "battle-meta", "Сюжетная сцена: " + state.quests.story_scene +
      (state.quests.story_completed ? " · История завершена" : "") +
      ". Задания NPC принимаются при встрече с ними в мире."));
  }

  function renderStory(container) {
    const story = state.story;
    const panel = element("div", "story-panel");
    panel.append(element("div", "eyebrow", "ХРОНИКИ БЕЗДНЫ"));
    panel.append(element("h3", "", story.title));
    if (typeof story.image === "string" && story.image.trim()) {
      const illustration = element("img", "story-illustration");
      illustration.src = story.image;
      illustration.alt = story.title || "Иллюстрация к главе Хроник Бездны";
      illustration.loading = "lazy";
      illustration.decoding = "async";
      illustration.addEventListener("error", () => illustration.remove(), { once: true });
      panel.append(illustration);
    }
    const narrative = element("div", "story-narrative");
    narrative.textContent = story.text;
    panel.append(narrative);
    if (story.completed) panel.append(element("p", "story-complete", "ЭПИЗОД ЗАВЕРШЁН · ИССЛЕДОВАНИЕ МИРА ОСТАЁТСЯ СВОБОДНЫМ"));
    const choices = element("div", "story-choices");
    if (!story.choices.length) {
      choices.append(element("p", "battle-meta", "На этом этапе новых решений нет. Ты можешь продолжить исследование или вернуться к главе позже."));
    }
    story.choices.forEach((choice) => {
      const button = element("button", "story-choice-button", choice.label);
      button.type = "button";
      button.addEventListener("click", () => storyChoice(choice.id, button));
      choices.append(button);
    });
    panel.append(choices);
    container.append(panel);
  }

  function renderBattle(container) {
    const battle = state.battle;
    if (state.battleNotice) container.append(element("p", "battle-meta battle-notice", state.battleNotice));
    if (!battle.active) {
      container.append(element("div", "battle-empty", "Нет активного боя. Начни сражение на текущем этаже башни. Состояние боя общее с Telegram-ботом."));
      const startButton = element("button", "primary-button", "⚔ НАЧАТЬ БОЙ");
      startButton.type = "button";
      startButton.addEventListener("click", () => battleAction("start", startButton));
      container.append(startButton);
      return;
    }
    const card = element("div", "battle-card");
    card.append(gameImage(enemyAsset(battle.battle.enemy), "battle-enemy-art", battle.battle.enemy.name));
    card.append(element("h3", "", battle.battle.enemy.name));
    card.append(element("div", "battle-meta", battle.mode === "world"
      ? (battle.battle.enemy.boss ? "СЮЖЕТНЫЙ БОСС · WINTER OF ABYSS" : "Случайная засада · Открытый мир · Без продвижения по Башне")
      : "Противник · " + (battle.battle.boss ? "Босс" : "Обычный враг")));
    if (battle.battle.enemy.boss) {
      card.append(element("div", "battle-meta", battle.battle.enemy.phase_two
        ? "🔥 ФАЗА II · " + (battle.battle.enemy.phase_label || "Ярость босса")
        : "◆ ФАЗА I · Босс готовит особую атаку"));
      if (battle.battle.enemy.special) {
        card.append(element("div", "battle-meta", "Особая атака: " + battle.battle.enemy.special));
      }
    }
    card.append(addDetailGrid([
      ["ЗДОРОВЬЕ ГЕРОЯ", battle.battle.player_hp + " HP"],
      ["ЗДОРОВЬЕ ВРАГА", battle.battle.enemy.hp + " / " + battle.battle.enemy.max_hp],
      ["УРОН ВРАГА", battle.battle.enemy.damage],
      ["ОТКАТ НАВЫКА", battle.battle.skill_cooldown],
      ["ХОДОВ ВРАГА", battle.battle.enemy_turns]
    ]));
    const log = element("ol", "log-list");
    battle.battle.log.forEach((line) => log.append(element("li", "", line)));
    card.append(log);
    const controls = element("div", "battle-controls");
    [
      ["attack", "⚔ АТАКА"],
      ["skill", battle.battle.skill_cooldown ? "⏳ НАВЫК" : "✨ НАВЫК"],
      ["defend", "🛡 ЗАЩИТА"],
      ["potion", "💊 ЗЕЛЬЕ"],
      ["escape", "↩ ПОБЕГ"]
    ].forEach(([action, label]) => {
      const button = element("button", "battle-action-button", label);
      button.type = "button";
      button.disabled = action === "skill" && battle.battle.skill_cooldown > 0;
      button.addEventListener("click", () => battleAction(action, button));
      controls.append(button);
    });
    card.append(controls);
    container.append(card);
  }

  function renderGuide(container) {
    const intro = element("p", "guide-intro", "Краткое руководство по NEXUS: исследуй мир, развивай героя, выполняй задания и открывай историю Башни. Разделы игры доступны в нижнем меню.");
    container.append(intro);
    const chapters = [
      ["🎮", "1. Навигация", "Переключайся между разделами с помощью нижнего меню. Если нужная вкладка не видна, пролистай меню влево или вправо."],
      ["🧙", "2. Герой и развитие", "Во вкладке «Герой» смотри здоровье, уровень и характеристики. В «Навыках» изучай способности и специализацию. Выбор специализации постоянный."],
      ["🧭", "3. Исследование мира", "Открой «Мир», выбери направление и перемещайся по области. Нажимай «Исследовать», чтобы находить предметы, встречать персонажей и получать задания. Внимательно читай события и варианты действий."],
      ["📖", "4. Сюжет", "Во вкладке «Сюжет» разворачивается отдельная история с решениями. Проходить её можно в удобное время; исследование мира и другие разделы доступны независимо."],
      ["⚔️", "5. Бои", "Выбирай атаку, навык, защиту, зелье или отступление. Следи за здоровьем и перезарядкой способностей. Победа может принести опыт, кредиты и добычу."],
      ["🎒", "6. Инвентарь и экипировка", "В «Сумке» используй фильтры, чтобы находить оружие, броню и расходники. Сравнивай бонусы предметов и экипируй подходящее снаряжение."],
      ["⚒️", "7. Мастерская и лавка", "В «Крафте» создавай и улучшай экипировку, используя материалы. В «Лавке» покупай и продавай доступные предметы за игровые кредиты."],
      ["📜", "8. Задания", "Во вкладке «Задания» проверяй цели, этапы и награды поручений. Выполняй указанные условия, чтобы продвигаться дальше и открывать новые возможности."],
      ["♧", "9. Совместная игра", "В разделе «Гильдия» доступны социальные функции: гильдии, группы, совместные активности, друзья и сообщения. Часть событий проводится по расписанию."],
      ["✉️", "10. Обратная связь", "Во вкладке «Связь» сообщай об ошибках и предлагай улучшения. Опиши, что произошло и что ожидалось. Не отправляй пароли, коды входа и личные данные."],
      ["💾", "11. Сохранение", "Прогресс персонажа привязан к твоему Telegram-аккаунту. Бот и Mini App используют одного героя. Не передавай доступ к своему аккаунту."]
    ];
    chapters.forEach(([icon, title, description]) => {
      const card = element("article", "guide-card");
      const heading = element("h3", "guide-card-title");
      heading.append(element("span", "guide-card-icon", icon), document.createTextNode(title));
      card.append(heading, element("p", "guide-card-text", description));
      container.append(card);
    });
    container.append(element("div", "guide-tip", "Команды бота: /app — открыть игру · /guide — инструкция · /rules — правила · /feedback — обратная связь."));
  }

  function renderFeedback(container) {
    container.append(element("p", "battle-meta", "Обратная связь предназначена для ошибок, проблем и предложений по игре. Политические обсуждения, угрозы, оскорбления, травля и разжигание ненависти запрещены."));
    if (state.feedbackNotice) container.append(element("p", "battle-meta battle-notice", state.feedbackNotice));
    if (!state.feedbackStatus) {
      if (!state.feedbackStatusLoading) {
        state.feedbackStatusLoading = true;
        api("/api/v1/feedback/status").then((status) => {
          state.feedbackStatus = status;
          state.feedbackStatusLoading = false;
          renderTab("feedback");
        }).catch(() => { state.feedbackStatusLoading = false; });
      }
      container.append(element("p", "feedback-hint", "Проверяем статус обратной связи…"));
      return;
    }
    if (state.feedbackStatus.is_banned) {
      container.append(element("h3", "panel-title", "⛔ Обратная связь заблокирована"));
      container.append(element("p", "battle-meta", "Блокировка касается только отправки обращений. Игра, персонаж и сохранение работают как обычно. Если блокировка ошибочна, отправь апелляцию администратору."));
      const appeal = element("textarea", "feedback-textarea");
      appeal.maxLength = 2000;
      appeal.rows = 5;
      appeal.placeholder = "Опиши, почему блокировку нужно пересмотреть (от 5 до 2000 символов).";
      const sendAppeal = element("button", "primary-button feedback-submit", "ОТПРАВИТЬ АПЕЛЛЯЦИЮ");
      sendAppeal.type = "button";
      sendAppeal.addEventListener("click", async () => {
        const text = appeal.value.trim();
        if (text.length < 5) { state.feedbackNotice = "Добавь подробности к апелляции (минимум 5 символов)."; renderTab("feedback"); return; }
        sendAppeal.disabled = true;
        try {
          await api("/api/v1/feedback/appeal", { method: "POST", body: { message: text } });
          state.feedbackNotice = "✓ Апелляция отправлена администратору.";
          renderTab("feedback");
        } catch (error) {
          state.feedbackNotice = error.message === "feedback_not_banned" ? "Сейчас блокировка не активна." : "Не удалось отправить апелляцию. Попробуй позже.";
          renderTab("feedback");
        }
      });
      container.append(appeal, sendAppeal);
      return;
    }
    const form = element("div", "feedback-form");
    const categoryLabel = element("label", "feedback-label", "ТЕМА СООБЩЕНИЯ");
    const category = element("select", "feedback-select");
    category.append(new Option("🐛 Баг", "bug"), new Option("⚠️ Проблема", "problem"), new Option("💡 Предложение", "idea"), new Option("✉️ Другое", "other"));
    categoryLabel.append(category);
    const messageLabel = element("label", "feedback-label");
    messageLabel.append(document.createTextNode("ОПИШИ СИТУАЦИЮ"));
    const message = element("textarea", "feedback-textarea");
    message.maxLength = 2000;
    message.rows = 6;
    message.placeholder = "Что произошло? Что ты ожидал увидеть? Если это баг, напиши, как его повторить.";
    messageLabel.append(message, element("div", "feedback-hint", "От 5 до 2000 символов. Не отправляй пароли и личные данные."));
    const attachmentLabel = element("label", "feedback-label");
    attachmentLabel.append(document.createTextNode("ФОТО ИЛИ ВИДЕО (НЕОБЯЗАТЕЛЬНО)"));
    const attachment = element("input", "feedback-select");
    attachment.type = "file";
    attachment.accept = "image/jpeg,image/png,image/webp,video/mp4";
    attachmentLabel.append(attachment, element("div", "feedback-hint", "До 10 МБ. Вложения поступают администратору на ручную проверку и не публикуются автоматически."));
    const submit = element("button", "primary-button feedback-submit", "ОТПРАВИТЬ СООБЩЕНИЕ");
    submit.type = "button";
    submit.addEventListener("click", async () => {
      if (submit.disabled) return;
      const text = message.value.trim();
      const file = attachment.files && attachment.files[0];
      if (!file && text.length < 5) { state.feedbackNotice = "Напиши сообщение (минимум 5 символов) или прикрепи фото/видео."; renderTab("feedback"); return; }
      if (file && file.size > 10 * 1024 * 1024) { state.feedbackNotice = "Файл превышает лимит 10 МБ."; renderTab("feedback"); return; }
      submit.disabled = true;
      submit.textContent = "ОТПРАВКА…";
      try {
        let body;
        if (file) {
          body = new FormData();
          body.append("category", category.value);
          body.append("message", text);
          body.append("attachment", file);
        } else body = { category: category.value, message: text };
        const result = await api("/api/v1/feedback", { method: "POST", body });
        state.feedbackNotice = result.pending_review ? "🛡 Вложение передано администратору на ручную проверку." : "✓ Сообщение №" + result.feedback_id + " принято. Спасибо!";
        renderTab("feedback");
      } catch (error) {
        const messages = {
          feedback_too_short: "Добавь больше подробностей.",
          feedback_too_long: "Сообщение превышает 2000 символов.",
          invalid_feedback_category: "Выбери категорию сообщения.",
          feedback_banned: "⛔ Обратная связь заблокирована. Открой раздел «Связь», чтобы отправить апелляцию.",
          feedback_warning_1: "⚠️ Предупреждение: сообщение не отправлено, поскольку нарушает правила обратной связи.",
          feedback_warning_2: "⛔ Последнее предупреждение: следующее подтверждённое нарушение приведёт к блокировке.",
          attachment_review_unavailable: "Приём вложений временно недоступен. Попробуй позже."
        };
        state.feedbackNotice = messages[error.message] || "Не удалось отправить сообщение. Проверь соединение и попробуй снова.";
        if (["feedback_banned", "feedback_warning_1", "feedback_warning_2"].includes(error.message)) {
          try { state.feedbackStatus = await api("/api/v1/feedback/status"); } catch (_) {}
        }
        renderTab("feedback");
      }
    });
    form.append(categoryLabel, messageLabel, attachmentLabel, submit);
    container.append(form);
  }

  function renderSocial(container) {
    const social = state.social;
    const guild = social.guild;
    const guildPanel = element("div", "social-panel");
    guildPanel.append(element("div", "eyebrow", "ГИЛЬДИЯ"));
    if (!guild.guild) {
      guildPanel.append(element("h3", "", "Найди союзников"));
      guildPanel.append(element("p", "battle-meta", "Создай собственную гильдию или вступи в существующую по коду приглашения. До 20 участников."));
      const createName = element("input", "social-input");
      createName.placeholder = "Название гильдии";
      createName.maxLength = 24;
      const createButton = element("button", "primary-button", "СОЗДАТЬ ГИЛЬДИЮ");
      createButton.type = "button";
      createButton.addEventListener("click", () => socialAction({ action: "create", name: createName.value }, createButton));
      const joinCode = element("input", "social-input");
      joinCode.placeholder = "Код гильдии";
      joinCode.maxLength = 8;
      const joinButton = element("button", "primary-button", "ВСТУПИТЬ ПО КОДУ");
      joinButton.type = "button";
      joinButton.addEventListener("click", () => socialAction({ action: "join", guild_id: joinCode.value }, joinButton));
      guildPanel.append(createName, createButton, joinCode, joinButton);

      const directoryHeading = element("div", "quick-actions-heading");
      directoryHeading.textContent = "ОТКРЫТЫЕ ГИЛЬДИИ";
      guildPanel.append(directoryHeading);
      const directorySearch = element("input", "social-input");
      directorySearch.placeholder = "Поиск гильдии по названию";
      directorySearch.maxLength = 24;
      const directoryList = element("div", "social-offers");
      const renderDirectory = () => {
        directoryList.replaceChildren();
        const query = directorySearch.value.trim().toLocaleLowerCase();
        const entries = (social.directory || []).filter((entry) =>
          entry.name.toLocaleLowerCase().includes(query)
        );
        if (!entries.length) {
          directoryList.append(element("p", "battle-meta", query
            ? "По этому запросу гильдий не найдено."
            : "Пока нет гильдий для вступления."));
          return;
        }
        entries.forEach((entry) => {
          const row = element("div", "social-offer");
          const info = element("div", "item-copy");
          info.append(element("strong", "", entry.name));
          info.append(element("small", "", "Глава: " + entry.leader_name +
            " · ур. " + entry.leader_level + " · " + entry.member_count + "/20 участников"));
          row.append(info);
          const join = element("button", "item-action-button", "ВСТУПИТЬ");
          join.type = "button";
          join.addEventListener("click", () =>
            socialAction({ action: "join", guild_id: entry.guild_id }, join));
          row.append(join);
          directoryList.append(row);
        });
      };
      directorySearch.addEventListener("input", renderDirectory);
      guildPanel.append(directorySearch, directoryList);
      renderDirectory();
    } else {
      guildPanel.append(element("h3", "", guild.guild.name));
      guildPanel.append(element("p", "battle-meta", "Код приглашения: " + guild.guild.id + " · " + (guild.guild.role === "leader" ? "Глава" : "Участник")));
      const guildProgress = element("div", "social-panel");
      const guildLevel = Number(guild.guild.level || 1);
      const guildXp = Number(guild.guild.guild_xp || 0);
      const nextXp = Number(guild.guild.next_level_xp || guildLevel * 500);
      guildProgress.append(element("div", "quick-actions-heading", "РАЗВИТИЕ ГИЛЬДИИ"));
      guildProgress.append(element("h3", "", "Уровень " + guildLevel + " · Казна " + Number(guild.guild.treasury || 0) + " кредитов"));
      const progressLabel = element("div", "skill-node-top");
      progressLabel.append(element("span", "", "ОПЫТ ГИЛЬДИИ"));
      progressLabel.append(element("span", "", guildXp + " / " + nextXp));
      guildProgress.append(progressLabel);
      const progressTrack = element("div", "xp-track");
      const progressFill = element("span");
      progressFill.style.width = Math.max(0, Math.min(100, guildXp / nextXp * 100)) + "%";
      progressTrack.append(progressFill);
      guildProgress.append(progressTrack);
      guildProgress.append(element("p", "battle-meta", "Добровольные взносы пополняют казну и дают гильдии опыт. Для следующего уровня нужно " + nextXp + " опыта."));
      const contributionActions = element("div", "social-actions");
      [50, 100, 250].forEach((amount) => {
        const donate = element("button", "item-action-button", "ВНЕСТИ " + amount);
        donate.type = "button";
        donate.addEventListener("click", () => socialAction({ action: "contribute", amount }, donate));
        contributionActions.append(donate);
      });
      guildProgress.append(contributionActions);
      guildPanel.append(guildProgress);

      const contractsPanel = element("div", "social-panel");
      contractsPanel.append(element("div", "quick-actions-heading", "КОНТРАКТЫ ГИЛЬДИИ"));
      contractsPanel.append(element("p", "battle-meta", "Общие цели обновляются каждую неделю по UTC. Вклад каждого участника учитывается в общем прогрессе; награда за цель начисляется автоматически один раз."));
      (guild.guild.contracts || []).forEach((contract) => {
        const card = element("article", "skill-node " + (contract.completed ? "available" : "locked"));
        const top = element("div", "skill-node-top");
        top.append(element("strong", "", contract.name));
        top.append(element("span", "skill-status", contract.completed ? "ВЫПОЛНЕНО" : "В РАБОТЕ"));
        card.append(top);
        card.append(element("p", "battle-meta", contract.description));
        const progressLabel = element("div", "skill-node-top");
        progressLabel.append(element("span", "", "ОБЩИЙ ПРОГРЕСС"));
        progressLabel.append(element("span", "", contract.progress + " / " + contract.goal + " " + contract.unit));
        card.append(progressLabel);
        const track = element("div", "xp-track");
        const fill = element("span");
        fill.style.width = Math.max(0, Math.min(100, contract.progress / contract.goal * 100)) + "%";
        track.append(fill);
        card.append(track);
        card.append(element("small", "skill-bonus", "Награда: " + contract.reward_text));
        if (contract.completed) card.append(element("span", "skill-status", "НАГРАДА УЖЕ ВЫДАНА ГИЛЬДИИ"));
        contractsPanel.append(card);
      });
      guildPanel.append(contractsPanel);
      const upgradePanel = element("div", "social-panel");
      upgradePanel.append(element("div", "quick-actions-heading", "УЛУЧШЕНИЯ ГИЛЬДИИ"));
      upgradePanel.append(element("p", "battle-meta", "Постоянные бонусы для совместных боёв. Казна общая: улучшения доступны всем участникам."));
      (guild.guild.upgrades || []).forEach((upgrade) => {
        const card = element("article", "skill-node " + (upgrade.maxed ? "available" : upgrade.can_purchase ? "available" : "locked"));
        const top = element("div", "skill-node-top");
        top.append(element("strong", "", upgrade.name));
        top.append(element("span", "skill-status", "РАНГ " + upgrade.level + "/" + upgrade.max_level));
        card.append(top);
        card.append(element("p", "battle-meta", upgrade.description));
        card.append(element("small", "skill-bonus", upgrade.effect));
        if (upgrade.maxed) {
          card.append(element("span", "skill-status", "МАКСИМУМ ДОСТИГНУТ"));
        } else {
          const requirement = "Требуется уровень гильдии " + upgrade.required_guild_level + " · Цена " + upgrade.next_cost + " ◈";
          card.append(element("small", "battle-meta", requirement));
          const buyUpgrade = element("button", "item-action-button", upgrade.unlocked ? "УЛУЧШИТЬ · " + upgrade.next_cost : "ЗАБЛОКИРОВАНО");
          buyUpgrade.type = "button";
          buyUpgrade.disabled = !upgrade.can_purchase;
          buyUpgrade.addEventListener("click", () => socialAction({ action: "upgrade", upgrade_id: upgrade.id }, buyUpgrade));
          card.append(buyUpgrade);
        }
        upgradePanel.append(card);
      });
      guildPanel.append(upgradePanel);
      const warPanel = element("div", "social-panel");
      warPanel.append(element("div", "eyebrow", "ТЕРРИТОРИИ И ВОЙНЫ"));
      warPanel.append(element("h3", "", "Гильдейские войны"));
      warPanel.append(element("p", "battle-meta", "Глава или офицер может вызвать другую гильдию на бой за нейтральную территорию или владение соперника. После принятия у участников есть 24 часа: каждый может внести один боевой вклад. Побеждает сторона с большим общим счётом; при равенстве территория остаётся защитнику."));
      const warData = guild.wars || { territories: [], wars: [] };
      (warData.territories || []).forEach((territory) => {
        const card = element("article", "skill-node " + (territory.owner_guild_id === guild.guild.id ? "available" : "locked"));
        card.append(element("strong", "", territory.name));
        card.append(element("p", "battle-meta", territory.region + " · " + (territory.owner_name ? "Владелец: " + territory.owner_name : "Нейтральная территория")));
        if (guild.guild.role === "leader" || guild.guild.role === "officer") {
          const targets = (guild.directory || []).filter((entry) => entry.guild_id !== guild.guild.id &&
            (!territory.owner_guild_id || entry.guild_id === territory.owner_guild_id));
          targets.forEach((target) => {
            const declare = element("button", "item-action-button", "ВЫЗОВ · " + target.name);
            declare.type = "button";
            declare.addEventListener("click", () => socialAction({ action: "declare_war", target_guild_id: target.guild_id, territory_id: territory.id }, declare));
            card.append(declare);
          });
        }
        warPanel.append(card);
      });
      const season = warData.season || { key: "", ranking: [], my_rank: null };
      const seasonPanel = element("article", "skill-node available");
      seasonPanel.append(element("div", "eyebrow", "СЕЗОННОЕ ВЛИЯНИЕ · " + season.key));
      seasonPanel.append(element("strong", "", "Рейтинг гильдий")); 
      if (warData.regional_control) {
        seasonPanel.append(element("p", "battle-meta", "Под контролем вашей гильдии территорий: " + warData.regional_control.owned_territories));
        if (warData.regional_control.credits_percent > 0) seasonPanel.append(element("p", "battle-meta", "Бонус к наградам за контроль: +" + warData.regional_control.credits_percent + "% кредитов и опыта в PvE."));
      }
      if (warData.season_reward) seasonPanel.append(element("p", "battle-meta", "Последняя сезонная награда: #" + warData.season_reward.rank + " место · +" + warData.season_reward.treasury_reward + " в казну · +" + warData.season_reward.xp_reward + " опыта гильдии."));
      if (season.my_rank) seasonPanel.append(element("p", "battle-meta", "Ваше место в сезоне: #" + season.my_rank));
      if (!(season.ranking || []).length) seasonPanel.append(element("p", "battle-meta", "Сезон только начинается. Внеси вклад в территориальные войны, чтобы заработать очки влияния."));
      (season.ranking || []).forEach((entry, index) => {
        seasonPanel.append(element("p", "battle-meta", (index + 1) + ". " + entry.name + " — " + entry.points + " очков · захватов: " + entry.territory_wins + " · оборон: " + entry.territory_defenses));
      });
      warPanel.append(seasonPanel);
      (warData.wars || []).forEach((war) => {
        const card = element("article", "skill-node available");
        const sideName = war.own_side === "attacker" ? war.defender_name : war.attacker_name;
        card.append(element("strong", "", war.territory_name + " · " + sideName));
        card.append(element("p", "battle-meta", "Счёт: " + war.attacker_name + " " + war.attacker_score + " — " + war.defender_score + " " + war.defender_name));
        if (war.status === "pending") {
          card.append(element("p", "skill-status", war.own_side === "defender" ? "ОЖИДАЕТ ОТВЕТА" : "ВЫЗОВ ОТПРАВЛЕН"));
          if (war.own_side === "defender" && (guild.guild.role === "leader" || guild.guild.role === "officer")) {
            [["accept_war","ПРИНЯТЬ"],["decline_war","ОТКЛОНИТЬ"]].forEach(([action,label]) => {
              const button = element("button", "item-action-button", label);
              button.type = "button";
              button.addEventListener("click", () => socialAction({ action, war_id: war.id }, button));
              card.append(button);
            });
          }
        } else {
          card.append(element("p", "battle-meta", "До завершения: " + new Date(war.ends_at * 1000).toLocaleString()));
          const attack = element("button", "item-action-button", war.has_acted ? "ВКЛАД УЖЕ ВНЕСЁН" : "ВНЕСТИ БОЕВОЙ ВКЛАД");
          attack.type = "button";
          attack.disabled = war.has_acted;
          attack.addEventListener("click", () => socialAction({ action: "war_attack", war_id: war.id }, attack));
          card.append(attack);
        }
        warPanel.append(card);
      });
      guildPanel.append(warPanel);
      const members = element("div", "social-members");
      guild.members.forEach((member) => {
        const row = element("div", "social-member" + (member.is_founder ? " social-member-founder" : ""));
        if (member.is_founder) {
          const emblem = element("img", "social-founder-avatar");
          emblem.src = member.founder_avatar_url || "/app/assets/founder-avatar.svg";
          emblem.alt = "Создатель NEXUS";
          emblem.decoding = "async";
          row.append(emblem);
        }
        const roleLabel = member.role === "leader" ? "ГЛАВА" : member.role === "officer" ? "ОФИЦЕР" : "УЧАСТНИК";
        row.append(element("span", "", (member.role === "leader" ? "♛ " : member.role === "officer" ? "⚔ " : "♙ ") + member.name +
          (member.is_founder ? " · FOUNDER" : "") + " · " + roleLabel + " · ур. " + member.level + " · этаж " + member.floor));
        const myRole = guild.guild.role;
        if (member.role !== "leader" && Number(member.user_id) !== Number(state.me.player.id)) {
          if (myRole === "leader" && member.role === "member") {
            const promote = element("button", "item-action-button", "НАЗНАЧИТЬ ОФИЦЕРОМ");
            promote.type = "button";
            promote.addEventListener("click", () => socialAction({ action: "promote", target_id: Number(member.user_id) }, promote));
            row.append(promote);
          } else if (myRole === "leader" && member.role === "officer") {
            const demote = element("button", "item-action-button secondary", "СНЯТЬ РАНГ");
            demote.type = "button";
            demote.addEventListener("click", () => socialAction({ action: "demote", target_id: Number(member.user_id) }, demote));
            row.append(demote);
          }
          if (myRole === "leader" || (myRole === "officer" && member.role === "member")) {
            const remove = element("button", "item-action-button secondary", "ИСКЛЮЧИТЬ");
            remove.type = "button";
            remove.addEventListener("click", () => {
              if (window.confirm("Исключить участника " + member.name + " из гильдии?")) {
                socialAction({ action: "remove_member", target_id: Number(member.user_id) }, remove);
              }
            });
            row.append(remove);
          }
        }
        members.append(row);
      });
      guildPanel.append(members);
      const board = element("div", "social-board");
      board.append(element("div", "quick-actions-heading", "ДОСКА ГИЛЬДИИ"));
      guild.messages.forEach((entry) => {
        board.append(element("p", "social-message", entry.name + ": " + entry.message));
      });
      if (!guild.messages.length) board.append(element("p", "battle-meta", "Пока нет сообщений."));
      const messageInput = element("textarea", "social-input");
      messageInput.placeholder = "Сообщение для гильдии (до 500 символов)";
      messageInput.maxLength = 500;
      const send = element("button", "primary-button", "ОТПРАВИТЬ");
      send.type = "button";
      send.addEventListener("click", () => socialAction({ action: "message", message: messageInput.value }, send));
      const leave = element("button", "item-action-button secondary", "ПОКИНУТЬ ГИЛЬДИЮ");
      leave.type = "button";
      leave.addEventListener("click", () => socialAction({ action: "leave" }, leave));
      guildPanel.append(board, messageInput, send, leave);
    }
    container.append(guildPanel);

    const partyPanel = element("div", "social-panel");
    partyPanel.append(element("div", "eyebrow", "ОТРЯД ПУТНИКОВ"));
    partyPanel.append(element("h3", "", "Свободный совместный отряд"));
    partyPanel.append(element("p", "battle-meta", "Создай отряд до четырёх игроков. Гильдия не требуется: пригласи друзей по коду или вступи в чужой отряд."));
    const partyData = social.party || { party: null };
    if (partyData.party) {
      const party = partyData.party;
      partyPanel.append(element("p", "skill-status", "ОТРЯД СОБРАН · " + party.member_count + "/" + party.max_members));
      partyPanel.append(element("p", "battle-meta", "Код приглашения: " + party.invite_code + " · Передай его другим игрокам."));
      const roster = element("div", "social-offers");
      party.members.forEach((member) => {
        const row = element("div", "social-offer");
        const copy = element("div", "item-copy");
        copy.append(element("strong", "", member.name + (member.is_me ? " · ТЫ" : "")));
        copy.append(element("small", "battle-meta", (member.role === "leader" ? "ЛИДЕР ОТРЯДА" : "УЧАСТНИК") + " · " +
          heroClassName(member.hero) + " · ур. " + member.level));
        row.append(copy);
        roster.append(row);
      });
      partyPanel.append(roster);
      const leaveParty = element("button", "item-action-button secondary", "ПОКИНУТЬ ОТРЯД");
      leaveParty.type = "button";
      leaveParty.addEventListener("click", () => partyAction({ action: "leave" }, leaveParty));
      partyPanel.append(leaveParty);
    } else {
      const inviteInput = element("input", "social-input");
      inviteInput.type = "text";
      inviteInput.maxLength = 6;
      inviteInput.autocomplete = "off";
      inviteInput.placeholder = "КОД ПРИГЛАШЕНИЯ · 6 СИМВОЛОВ";
      inviteInput.setAttribute("aria-label", "Код приглашения в отряд");
      inviteInput.addEventListener("input", () => {
        inviteInput.value = inviteInput.value.toUpperCase().replace(/[^A-F0-9]/g, "").slice(0, 6);
      });
      const joinParty = element("button", "primary-button", "ПРИСОЕДИНИТЬСЯ ПО КОДУ");
      joinParty.type = "button";
      joinParty.addEventListener("click", () => partyAction({ action: "join", invite_code: inviteInput.value }, joinParty));
      const createParty = element("button", "item-action-button", "СОЗДАТЬ НОВЫЙ ОТРЯД");
      createParty.type = "button";
      createParty.addEventListener("click", () => partyAction({ action: "create" }, createParty));
      partyPanel.append(inviteInput, joinParty, createParty);
    }
    container.append(partyPanel);

    if (!partyData.party) {
      const queue = social.matchmaking || { status: "idle" };
      const queuePanel = element("div", "social-panel");
      queuePanel.append(element("div", "eyebrow", "АВТОПОДБОР"));
      queuePanel.append(element("h3", "", "Найти отряд"));
      if (queue.status === "waiting") {
        queuePanel.append(element("p", "battle-meta", "Ищем игроков · " + (queue.players_found || 1) + "/2 минимум. Подбор действует 15 минут."));
        const cancelQueue = element("button", "item-action-button secondary", "ОТМЕНИТЬ ПОИСК");
        cancelQueue.type = "button";
        cancelQueue.addEventListener("click", () => matchmakingAction({ action: "leave" }, cancelQueue));
        queuePanel.append(cancelQueue);
      } else {
        queuePanel.append(element("p", "battle-meta", "Автоматически соберём отряд до четырёх игроков с тем же регионом и сложностью."));
        const queueDifficulty = element("select", "social-input");
        [["normal","Обычная сложность"],["hard","Сложная сложность"],["nightmare","Кошмар"]].forEach(([value,label]) => {
          const option = element("option", "", label); option.value = value; queueDifficulty.append(option);
        });
        const queueRegion = element("select", "social-input");
        [["ashlands","Пепельные пустоши"],["sunken","Затонувший город"],["solar","Солнечный некрополь"],["frost","Мёрзлая граница"],["rift","Разлом Бездны"]].forEach(([value,label]) => {
          const option = element("option", "", label); option.value = value; queueRegion.append(option);
        });
        const findParty = element("button", "primary-button", "НАЙТИ ИГРОКОВ");
        findParty.type = "button";
        findParty.addEventListener("click", () => matchmakingAction({ action: "join", difficulty: queueDifficulty.value, region: queueRegion.value }, findParty));
        queuePanel.append(queueDifficulty, queueRegion, findParty);
      }
      container.append(queuePanel);
    }

    const friendsData = social.friends || { friends: [], incoming: [], outgoing: [], unread: 0 };
    const friendsPanel = element("div", "social-panel");
    friendsPanel.append(element("div", "eyebrow", "СВЯЗИ"));
    friendsPanel.append(element("h3", "", "Друзья и личные сообщения"));
    friendsPanel.append(element("p", "battle-meta", "Ищи игроков по имени, отправляй заявки и общайся с теми, кто принял приглашение."));
    const friendSearch = element("input", "social-input");
    friendSearch.placeholder = "Имя игрока · минимум 3 символа";
    friendSearch.maxLength = 24;
    const searchFriends = element("button", "item-action-button", "НАЙТИ ИГРОКА");
    searchFriends.type = "button";
    const searchResults = element("div", "social-offers");
    searchFriends.addEventListener("click", async () => {
      if (searchFriends.disabled) return;
      searchFriends.disabled = true;
      try {
        const response = await api("/api/v1/friends/action", { method: "POST", body: { action: "search", query: friendSearch.value } });
        searchResults.replaceChildren();
        (response.result.results || []).forEach((player) => {
          const row = element("div", "social-offer");
          row.append(element("div", "item-copy", player.name + " · ур. " + player.level));
          const request = element("button", "item-action-button", "ДОБАВИТЬ");
          request.type = "button";
          request.addEventListener("click", () => friendAction({ action: "request", target_id: player.user_id }, request));
          row.append(request);
          searchResults.append(row);
        });
        if (!response.result.results.length) searchResults.append(element("p", "battle-meta", "Игроки не найдены."));
      } catch (error) {
        window.alert(error.message === "search_query_too_short" ? "Введи не менее трёх символов." : "Не удалось найти игрока.");
      } finally {
        searchFriends.disabled = false;
      }
    });
    friendsPanel.append(friendSearch, searchFriends, searchResults);
    if (friendsData.incoming.length) {
      friendsPanel.append(element("div", "eyebrow", "ВХОДЯЩИЕ ЗАЯВКИ"));
      friendsData.incoming.forEach((player) => {
        const row = element("div", "social-offer");
        row.append(element("div", "item-copy", player.name + " · ур. " + player.level));
        const accept = element("button", "item-action-button", "ПРИНЯТЬ");
        accept.type = "button";
        accept.addEventListener("click", () => friendAction({ action: "accept", target_id: player.user_id }, accept));
        const decline = element("button", "item-action-button secondary", "ОТКЛОНИТЬ");
        decline.type = "button";
        decline.addEventListener("click", () => friendAction({ action: "decline", target_id: player.user_id }, decline));
        row.append(accept, decline);
        friendsPanel.append(row);
      });
    }
    friendsPanel.append(element("div", "eyebrow", "МОИ ДРУЗЬЯ · " + friendsData.friends.length));
    friendsData.friends.forEach((player) => {
      const row = element("div", "social-offer");
      row.append(element("div", "item-copy", player.name + " · ур. " + player.level));
      const openChat = element("button", "item-action-button", "НАПИСАТЬ");
      openChat.type = "button";
      openChat.addEventListener("click", () => friendChat(player, friendsPanel));
      const removeFriend = element("button", "item-action-button secondary", "УДАЛИТЬ");
      removeFriend.type = "button";
      removeFriend.addEventListener("click", () => friendAction({ action: "remove", target_id: player.user_id }, removeFriend));
      row.append(openChat, removeFriend);
      friendsPanel.append(row);
    });
    if (friendsData.outgoing.length) {
      friendsPanel.append(element("p", "battle-meta", "Ожидают ответа: " + friendsData.outgoing.map((p) => p.name).join(", ")));
    }
    container.append(friendsPanel);

    const partyExpedition = social.party_expedition || { available: false, expedition: null };
    if (partyData.party && partyExpedition.available) {
      const expeditionPanel = element("div", "social-panel");
      expeditionPanel.append(element("div", "eyebrow", "СОВМЕСТНЫЙ ПОХОД"));
      expeditionPanel.append(element("h3", "", "Экспедиция свободного отряда"));
      const expedition = partyExpedition.expedition;
      if (!expedition) {
        expeditionPanel.append(element("p", "battle-meta", "Лидер может открыть экспедицию. Для выхода потребуется минимум два участника."));
        if (party.is_leader) {
          const difficulty = element("select", "social-input");
          [["normal","Обычная сложность"],["hard","Сложная сложность"],["nightmare","Кошмар"]].forEach(([value,label]) => {
            const option = element("option", "", label); option.value = value; difficulty.append(option);
          });
          const region = element("select", "social-input");
          [["ashlands","Пепельные пустоши"],["sunken","Затонувший город"],["solar","Солнечный некрополь"],["frost","Мёрзлая граница"],["rift","Разлом Бездны"]].forEach(([value,label]) => {
            const option = element("option", "", label); option.value = value; region.append(option);
          });
          const start = element("button", "primary-button", "СОЗДАТЬ ЭКСПЕДИЦИЮ");
          start.type = "button";
          start.addEventListener("click", () => partyExpeditionAction({action:"start",difficulty:difficulty.value,region:region.value}, start));
          expeditionPanel.append(difficulty, region, start);
        } else {
          expeditionPanel.append(element("p", "battle-meta", "Ожидаем, пока лидер откроет экспедицию."));
        }
      } else {
        expeditionPanel.append(element("p", "skill-status", expedition.stage_name.toUpperCase()));
        expeditionPanel.append(element("p", "battle-meta", expedition.region_name + " · " + expedition.difficulty_label + " · " + expedition.participants.length + "/4 участников"));
        const roster = element("div", "social-offers");
        expedition.participants.forEach((member) => {
          const row = element("div", "social-offer");
          row.append(element("div", "item-copy", member.name + " · " + heroClassName(member.hero) + " · " + (member.role || "Участник") + " · ур. " + member.level));
          if (member.role_bonus) row.append(element("small", "battle-meta", member.role_bonus));
          roster.append(row);
        });
        expeditionPanel.append(roster);
        if (expedition.status === "recruiting") {
          if (!expedition.is_participant) {
            const join = element("button", "primary-button", "ВСТУПИТЬ В ЭКСПЕДИЦИЮ");
            join.type = "button"; join.addEventListener("click", () => partyExpeditionAction({action:"join"}, join));
            expeditionPanel.append(join);
          }
          if (expedition.is_leader) {
            const depart = element("button", "primary-button", "НАЧАТЬ ПОХОД");
            depart.type = "button"; depart.disabled = expedition.participants.length < 2;
            depart.addEventListener("click", () => partyExpeditionAction({action:"depart"}, depart));
            expeditionPanel.append(depart);
            const cancel = element("button", "item-action-button secondary", "ОТМЕНИТЬ СБОР");
            cancel.type = "button"; cancel.addEventListener("click", () => partyExpeditionAction({action:"cancel"}, cancel));
            expeditionPanel.append(cancel);
          }
        } else if (expedition.status === "active") {
          if (expedition.stage < 2) {
            expeditionPanel.append(element("p", "battle-meta", expedition.stage === 0
              ? "Общий выбор маршрута: безопасный путь или опасный путь с большей добычей."
              : "Преодолейте древнюю ловушку: обезвредить её или прорваться силой."));
            const choices = expedition.stage === 0
              ? [["safe","БЕЗОПАСНЫЙ МАРШРУТ"],["dangerous","ОПАСНЫЙ МАРШРУТ"]]
              : [["disarm","ОБЕЗВРЕДИТЬ"],["rush","ПРОРВАТЬСЯ"]];
            choices.forEach(([choice,label]) => {
              const vote = element("button", "item-action-button", label);
              vote.type = "button";
              vote.addEventListener("click", () => partyExpeditionAction({action:expedition.stage === 0 ? "route" : "hazard",choice}, vote));
              expeditionPanel.append(vote);
            });
            expeditionPanel.append(element("p", "battle-meta", "Решения: " + expedition.votes.cast + "/" + expedition.votes.required));
          } else {
            expeditionPanel.append(element("p", "battle-meta", expedition.enemy_name + " · HP " + expedition.enemy_hp.toLocaleString("ru-RU") + "/" + expedition.max_hp.toLocaleString("ru-RU")));
            expeditionPanel.append(element("p", "skill-status", "БОСС " + (expedition.boss_number || 1) + "/3 · " + (expedition.boss_phase || "Первая фаза")));
            expeditionPanel.append(element("p", "battle-meta", "В подземелье три босса. После первых двух побед отряд продолжит бой без выдачи промежуточной награды."));
            expeditionPanel.append(element("p", "battle-meta", "Общий запас сил: " + expedition.team_hp.toLocaleString("ru-RU") + "/" + expedition.team_max_hp.toLocaleString("ru-RU") + " · раунд " + expedition.round));
            expeditionPanel.append(element("p", "battle-meta", "Ход: " + expedition.turn_name));
            const attack = element("button", "primary-button", expedition.is_my_turn ? "АТАКОВАТЬ · БОСС " + (expedition.boss_number || 1) + "/3" : "ОЖИДАНИЕ СВОЕГО ХОДА");
            attack.type = "button"; attack.disabled = !expedition.is_my_turn;
            attack.addEventListener("click", () => partyExpeditionAction({action:"attack"}, attack));
            expeditionPanel.append(attack);
            if (expedition.can_support) {
              const support = element("button", "item-action-button", "ПСИ-ИМПУЛЬС · ЛЕЧИТЬ ОТРЯД");
              support.type = "button";
              support.addEventListener("click", () => partyExpeditionAction({action:"support"}, support));
              expeditionPanel.append(support);
            }
          }
          const retreat = element("button", "item-action-button secondary", "ОТСТУПИТЬ");
          retreat.type = "button"; retreat.addEventListener("click", () => partyExpeditionAction({action:"retreat"}, retreat));
          expeditionPanel.append(retreat);
        } else if (expedition.status === "completed") {
          expeditionPanel.append(element("p", "skill-status", "СТРАЖ ПОВЕРЖЕН · НАГРАДА КАЖДОМУ УЧАСТНИКУ"));
          expeditionPanel.append(element("p", "battle-meta", "+" + expedition.reward_credits + " кредитов · +" + expedition.reward_xp + " XP"));
        } else {
          expeditionPanel.append(element("p", "battle-meta", "Экспедиция завершена без победы. Можно открыть новый поход."));
        }
        if (expedition.status !== "recruiting" && expedition.status !== "active" && expedition.is_leader) {
          const restart = element("button", "primary-button", "ОТКРЫТЬ НОВУЮ ЭКСПЕДИЦИЮ");
          restart.type = "button";
          restart.addEventListener("click", () => partyExpeditionAction({
            action: "start", difficulty: expedition.difficulty || "normal", region: expedition.region || "ashlands"
          }, restart));
          expeditionPanel.append(restart);
        }
      }
      container.append(expeditionPanel);
    }

    const boss = social.world_boss || null;
    if (boss) {
      const bossPanel = element("div", "social-panel");
      bossPanel.append(element("div", "eyebrow", "ОБЩЕМИРОВОЕ СОБЫТИЕ"));
      bossPanel.append(element("h3", "", "Мировой босс · " + boss.name));
      bossPanel.append(element("p", "battle-meta", "Общий противник для всех игроков и гильдий. Каждый герой может нанести один удар за неделю; общий урон гильдий формирует рейтинг."));
      const hpLabel = element("div", "skill-node-top");
      hpLabel.append(element("span", "", "ЗДОРОВЬЕ БОССА"));
      hpLabel.append(element("span", "", boss.hp.toLocaleString("ru-RU") + " / " + boss.max_hp.toLocaleString("ru-RU")));
      bossPanel.append(hpLabel);
      const hpTrack = element("div", "xp-track");
      const hpFill = element("span");
      hpFill.style.width = Math.max(0, Math.min(100, boss.hp / boss.max_hp * 100)) + "%";
      hpTrack.append(hpFill);
      bossPanel.append(hpTrack);
      bossPanel.append(element("p", "battle-meta", "Участников: " + boss.participants + " · Нанесено урона: " + boss.total_damage.toLocaleString("ru-RU") + " · До завершения: " + new Date(boss.ends_at * 1000).toLocaleString()));
      if (boss.status === "active") {
        const attack = element("button", "primary-button", boss.has_attacked ? "ТЫ УЖЕ АТАКОВАЛ НА ЭТОЙ НЕДЕЛЕ" : "АТАКОВАТЬ МИРОВОГО БОССА");
        attack.type = "button";
        attack.disabled = boss.has_attacked;
        attack.addEventListener("click", () => worldBossAction(attack));
        bossPanel.append(attack);
      } else {
        bossPanel.append(element("p", "skill-status", boss.status === "defeated" ? "БОСС ПОВЕРЖЕН · НАГРАДЫ НАЧИСЛЕНЫ" : "СОБЫТИЕ ЗАВЕРШЕНО · НАГРАДЫ НАЧИСЛЕНЫ"));
      }
      if (boss.my_damage) bossPanel.append(element("p", "skill-bonus", "Твой вклад: " + boss.my_damage.toLocaleString("ru-RU") + " урона."));
      bossPanel.append(element("small", "battle-meta", boss.reward));
      if (boss.my_rank) bossPanel.append(element("p", "skill-bonus", "Твоё место среди героев: №" + boss.my_rank));
      if (boss.player_ranking && boss.player_ranking.length) {
        bossPanel.append(element("div", "quick-actions-heading", "ЛИЧНЫЙ РЕЙТИНГ ГЕРОЕВ"));
        boss.player_ranking.forEach((entry, index) => {
          bossPanel.append(element("p", entry.is_me ? "social-message skill-bonus" : "social-message",
            (index + 1) + ". " + entry.name + (entry.is_me ? " · ТЫ" : "") + " · " + entry.damage.toLocaleString("ru-RU") + " урона"));
        });
      }
      if (boss.guild_ranking.length) {
        bossPanel.append(element("div", "quick-actions-heading", "РЕЙТИНГ ГИЛЬДИЙ"));
        boss.guild_ranking.forEach((entry, index) => {
          bossPanel.append(element("p", "social-message", (index + 1) + ". " + entry.name + " · " + entry.damage.toLocaleString("ru-RU") + " урона · " + entry.participants + " участников"));
        });
      }
      container.append(bossPanel);
    }


    const worldEvent = social.world_event || null;
    if (worldEvent) {
      const eventPanel = element("div", "social-panel");
      eventPanel.append(element("div", "eyebrow", "ВРЕМЕННОЕ СОБЫТИЕ РЕГИОНА"));
      eventPanel.append(element("h3", "", worldEvent.name));
      eventPanel.append(element("p", "battle-meta", worldEvent.description));
      const progressLabel = element("div", "skill-node-top");
      progressLabel.append(element("span", "", "ОБЩИЙ ПРОГРЕСС"));
      progressLabel.append(element("span", "", worldEvent.current_score.toLocaleString("ru-RU") + " / " + worldEvent.target_score.toLocaleString("ru-RU")));
      eventPanel.append(progressLabel);
      const progressTrack = element("div", "xp-track");
      const progressFill = element("span");
      progressFill.style.width = Math.max(0, Math.min(100, worldEvent.current_score / worldEvent.target_score * 100)) + "%";
      progressTrack.append(progressFill);
      eventPanel.append(progressTrack);
      eventPanel.append(element("p", "battle-meta", "Регион: " + worldEvent.region_name + " · Участников: " + worldEvent.participants + " · Завершение: " + new Date(worldEvent.ends_at * 1000).toLocaleString()));
      if (worldEvent.status === "active") {
        const contribute = element("button", "primary-button", worldEvent.has_contributed ? "ТВОЙ ВКЛАД УЖЕ УЧТЁН" : "ВНЕСТИ ВКЛАД В СОБЫТИЕ");
        contribute.type = "button";
        contribute.disabled = worldEvent.has_contributed;
        contribute.addEventListener("click", () => worldEventAction(contribute));
        eventPanel.append(contribute);
      } else {
        eventPanel.append(element("p", "skill-status", worldEvent.status === "completed" ? "РЕГИОНАЛЬНОЕ СОБЫТИЕ УСПЕШНО ЗАВЕРШЕНО" : "СРОК СОБЫТИЯ ИСТЁК · НАГРАДЫ ВЫДАНЫ"));
      }
      if (worldEvent.my_score) eventPanel.append(element("p", "skill-bonus", "Твой вклад: " + worldEvent.my_score.toLocaleString("ru-RU") + " очков · место №" + worldEvent.my_rank + "."));
      eventPanel.append(element("small", "battle-meta", worldEvent.reward));
      if (worldEvent.guild_ranking.length) {
        eventPanel.append(element("div", "quick-actions-heading", "ВКЛАД ГИЛЬДИЙ"));
        worldEvent.guild_ranking.forEach((entry, index) => {
          eventPanel.append(element("p", "social-message", (index + 1) + ". " + entry.name + " · " + entry.score.toLocaleString("ru-RU") + " очков · " + entry.participants + " участников"));
        });
      }
      container.append(eventPanel);
    }

    const duelPanel = element("div", "social-panel");
    duelPanel.append(element("div", "eyebrow", "АРЕНА ГИЛЬДИИ"));
    duelPanel.append(element("h3", "", "Дуэли между игроками"));
    duelPanel.append(element("p", "battle-meta", "Вызовы доступны участникам одной гильдии. Бои пошаговые, характеристики фиксируются на момент вызова. Дуэли не расходуют здоровье и не меняют кредиты, опыт или экипировку."));
    const membersForDuel = guild.guild ? (guild.members || []) : [];
    membersForDuel.filter((member) => Number(member.user_id) !== Number(state.me.player.id)).forEach((member) => {
      const challenge = element("button", "item-action-button", "ВЫЗВАТЬ · " + member.name);
      challenge.type = "button";
      challenge.addEventListener("click", () => pvpAction({ action: "challenge", opponent_id: Number(member.user_id) }, challenge));
      duelPanel.append(challenge);
    });
    const duels = social.duels || [];
    if (!duels.length) duelPanel.append(element("p", "battle-meta", "Активных вызовов нет."));
    duels.forEach((duel) => {
      const mine = duel.is_challenger;
      const opponentName = mine ? duel.opponent_name : duel.challenger_name;
      const card = element("article", "skill-node available");
      card.append(element("strong", "", (duel.status === "pending" ? "ВЫЗОВ · " : "ДУЭЛЬ · ") + opponentName));
      if (duel.status === "pending") {
        card.append(element("p", "battle-meta", mine ? "Ожидается ответ соперника." : "Тебя вызывают на дуэль."));
        if (!mine) {
          [["accept","ПРИНЯТЬ"],["decline","ОТКЛОНИТЬ"]].forEach(([action,label]) => {
            const button = element("button", "item-action-button", label);
            button.type = "button";
            button.addEventListener("click", () => pvpAction({ action, duel_id: duel.id }, button));
            card.append(button);
          });
        }
      } else {
        const s = duel.state;
        const meKey = mine ? "challenger" : "opponent";
        const enemyKey = mine ? "opponent" : "challenger";
        const me = s[meKey], enemy = s[enemyKey];
        card.append(element("p", "battle-meta", "Ты: " + me.hp + "/" + me.max_hp + " HP · Соперник: " + enemy.hp + "/" + enemy.max_hp + " HP"));
        card.append(element("p", "skill-status", Number(s.turn_user_id) === Number(state.me.player.id) ? "ТВОЙ ХОД" : "ХОД СОПЕРНИКА"));
        (s.log || []).slice(-3).forEach((line) => card.append(element("small", "battle-meta", line)));
        if (Number(s.turn_user_id) === Number(state.me.player.id)) {
          [["attack","АТАКА"],["skill","УСИЛЕННЫЙ УДАР"],["defend","ЗАЩИТА"],["surrender","СДАТЬСЯ"]].forEach(([action,label]) => {
            const button = element("button", "item-action-button", label);
            button.type = "button";
            button.addEventListener("click", () => pvpAction({ action, duel_id: duel.id }, button));
            card.append(button);
          });
        }
      }
      duelPanel.append(card);
    });
    container.append(duelPanel);

    const coopPanel = element("div", "social-panel");
    coopPanel.append(element("div", "eyebrow", "СОВМЕСТНОЕ ИСПЫТАНИЕ"));
    coopPanel.append(element("h3", "", "Босс гильдии"));
    const coop = social.coop || { available: false, battle: null };
    if (!coop.available) {
      coopPanel.append(element("p", "battle-meta", "Для совместного боя сначала вступи в гильдию."));
    } else if (!coop.battle) {
      coopPanel.append(element("p", "battle-meta", "Собери отряд из двух–четырёх участников и сразитесь с усиленным противником Башни."));
      const start = element("button", "primary-button", "СОЗВАТЬ СОВМЕСТНЫЙ БОЙ");
      start.type = "button";
      start.addEventListener("click", () => coopAction("start", start));
      coopPanel.append(start);
    } else {
      const battle = coop.battle;
      coopPanel.append(element("p", "battle-meta", "Этаж " + battle.floor + " · Участники: " + battle.participants.map((p) => p.name).join(", ")));
      const hpLabel = element("div", "skill-node-top");
      hpLabel.append(element("span", "", "ЗДОРОВЬЕ БОССА"));
      hpLabel.append(element("span", "", battle.enemy_hp + " / " + battle.max_hp));
      coopPanel.append(hpLabel);
      const track = element("div", "xp-track");
      const fill = element("span");
      fill.style.width = Math.max(0, Math.min(100, battle.enemy_hp / battle.max_hp * 100)) + "%";
      track.append(fill);
      coopPanel.append(track);
      if (battle.status === "recruiting" && !battle.is_participant) {
        const join = element("button", "primary-button", "ПРИСОЕДИНИТЬСЯ К ОТРЯДУ");
        join.type = "button";
        join.addEventListener("click", () => coopAction("join", join));
        coopPanel.append(join);
      } else if (battle.status === "recruiting") {
        coopPanel.append(element("p", "battle-meta", "Отряд набирается. Пригласи ещё одного участника, чтобы начать бой."));
      } else if (battle.is_my_turn) {
        const attack = element("button", "primary-button", "АТАКОВАТЬ БОССА");
        attack.type = "button";
        attack.addEventListener("click", () => coopAction("attack", attack));
        coopPanel.append(attack);
      } else {
        coopPanel.append(element("p", "battle-meta", "Ход другого участника: " + battle.turn_name));
      }
    }
    container.append(coopPanel);

    const expeditionPanel = element("div", "social-panel");
    expeditionPanel.append(element("div", "eyebrow", "ГИЛЬДЕЙСКИЙ ПОХОД"));
    expeditionPanel.append(element("h3", "", "Экспедиция в руины Бездны"));
    expeditionPanel.append(element("p", "battle-meta", "Совместный поход из четырёх этапов: выбор маршрута, древняя ловушка, Смотритель печати и финальный бой со Стражем разлома. Отряд — от двух до четырёх участников."));
    const expeditionData = social.expedition || { available: false, expedition: null };
    if (!expeditionData.available) {
      expeditionPanel.append(element("p", "battle-meta", "Для экспедиции необходимо состоять в гильдии."));
    } else if (!expeditionData.expedition || ["completed", "retreated", "abandoned", "defeated"].includes(expeditionData.expedition.status)) {
      if (expeditionData.expedition) {
        const previous = expeditionData.expedition;
        expeditionPanel.append(element("p", "skill-status", previous.status === "completed" ? "ПОСЛЕДНИЙ ПОХОД УСПЕШЕН" : previous.status === "defeated" ? "ОТРЯД ПАЛ В БОЮ" : previous.status === "abandoned" ? "ОТРЯД РАСПУЩЕН" : "ПОСЛЕДНИЙ ПОХОД ПРЕРВАН"));
        if (previous.status === "defeated") expeditionPanel.append(element("p", "battle-meta", "Страж одолел отряд. Награда не выдана; павшие герои восстановились до 25% здоровья."));
        if (previous.status === "completed") expeditionPanel.append(element("p", "battle-meta", "Каждый участник получил " + previous.reward_credits + " кредитов, " + previous.reward_xp + " XP и материал: " + (previous.reward_item_name || "добыча") + ". Гильдия получила 500 кредитов в казну и 400 опыта."));
      }
      const startExpedition = element("button", "primary-button", "СОЗВАТЬ ЭКСПЕДИЦИЮ");
      startExpedition.type = "button";
      startExpedition.addEventListener("click", () => expeditionAction({ action: "start" }, startExpedition));
      expeditionPanel.append(startExpedition);
    } else {
      const expedition = expeditionData.expedition;
      expeditionPanel.append(element("p", "battle-meta", expedition.stage_name + " · Отряд: " + expedition.participants.map((p) => p.name).join(", ")));
      const roles = element("div", "social-offers");
      expedition.participants.forEach((member) => {
        const role = element("div", "social-offer");
        const copy = element("div", "item-copy");
        copy.append(element("strong", "", member.name + " · " + (member.role || "Боец")));
        copy.append(element("small", "battle-meta", member.role_bonus || "Без классового бонуса"));
        role.append(copy);
        roles.append(role);
      });
      expeditionPanel.append(roles);
      const roster = element("div", "social-offers");
      expedition.stages.forEach((stage, index) => {
        const item = element("div", "skill-node " + (index < expedition.stage ? "available" : index === expedition.stage ? "available" : "locked"));
        item.append(element("strong", "", (index + 1) + ". " + stage.name));
        if (index === expedition.stage) item.append(element("small", "battle-meta", stage.description));
        if (index < expedition.stage) item.append(element("span", "skill-status", "ПРОЙДЕНО"));
        roster.append(item);
      });
      expeditionPanel.append(roster);
      if (expedition.status === "recruiting") {
        expeditionPanel.append(element("p", "battle-meta", "Набор отряда открыт. Для выхода в поход нужно минимум два участника."));
        if (!expedition.is_participant) {
          const joinExpedition = element("button", "primary-button", "ПРИСОЕДИНИТЬСЯ");
          joinExpedition.type = "button";
          joinExpedition.addEventListener("click", () => expeditionAction({ action: "join" }, joinExpedition));
          expeditionPanel.append(joinExpedition);
        } else {
          const depart = element("button", "primary-button", "ОТПРАВИТЬСЯ В ПОХОД");
          depart.type = "button";
          depart.disabled = expedition.participants.length < 2;
          depart.addEventListener("click", () => expeditionAction({ action: "depart" }, depart));
          expeditionPanel.append(depart);
        }
      } else if (expedition.stage === 0) {
        const votes = expedition.votes || { safe: 0, dangerous: 0, cast: 0, required: expedition.participants.length };
        expeditionPanel.append(element("p", "battle-meta", "Каждый участник голосует. Решение вступит в силу после голосования всего отряда; при равенстве выбирается безопасный маршрут."));
        expeditionPanel.append(element("p", "skill-status", "ГОЛОСА · безопасный " + votes.safe + " / опасный " + votes.dangerous + " · подано " + votes.cast + " из " + votes.required));
        [["safe","БЕЗОПАСНЫЙ МАРШРУТ"],["dangerous","ОПАСНЫЙ МАРШРУТ · БОЛЬШАЯ НАГРАДА"]].forEach(([choice,label]) => {
          const button = element("button", "item-action-button", (votes.my_vote === choice ? "✓ " : "") + label);
          button.type = "button";
          button.addEventListener("click", () => expeditionAction({ action: "route", choice }, button));
          expeditionPanel.append(button);
        });
      } else if (expedition.stage === 1) {
        const votes = expedition.votes || { disarm: 0, rush: 0, cast: 0, required: expedition.participants.length };
        expeditionPanel.append(element("p", "battle-meta", "Отряд совместно выбирает тактику. Обезвредить ловушку безопаснее; прорыв ранит героев, но увеличивает награду и силу Стража. Решение фиксируется после голосования всех."));
        expeditionPanel.append(element("p", "skill-status", "ГОЛОСА · обезвредить " + votes.disarm + " / прорваться " + votes.rush + " · подано " + votes.cast + " из " + votes.required));
        [["disarm","ОБЕЗВРЕДИТЬ ЛОВУШКУ"],["rush","ПРОРВАТЬСЯ · РИСК УРОНА"]].forEach(([choice,label]) => {
          const button = element("button", "item-action-button", (votes.my_vote === choice ? "✓ " : "") + label);
          button.type = "button";
          button.addEventListener("click", () => expeditionAction({ action: "hazard", choice }, button));
          expeditionPanel.append(button);
        });
      } else {
        const hpLabel = element("div", "skill-node-top");
        hpLabel.append(element("span", "", (expedition.enemy_name || (expedition.stage === 2 ? "СМОТРИТЕЛЬ ПЕЧАТИ" : "СТРАЖ РАЗЛОМА")).toUpperCase()));
        hpLabel.append(element("span", "", expedition.enemy_hp + " / " + expedition.max_hp));
        expeditionPanel.append(hpLabel);
        const hpTrack = element("div", "xp-track");
        const hpFill = element("span");
        hpFill.style.width = Math.max(0, Math.min(100, expedition.enemy_hp / expedition.max_hp * 100)) + "%";
        hpTrack.append(hpFill);
        expeditionPanel.append(hpTrack);
        if (expedition.stage === 3) {
          expeditionPanel.append(element("p", "battle-meta", "ФАЗА " + (expedition.boss_phase || 1) + " · " + ((expedition.boss_phase || 1) >= 2 ? "ЯРОСТЬ РАЗЛОМА" : "СТРАЖ ПРОБУЖДАЕТСЯ")));
          const votes = expedition.tactic_votes || { assault: 0, guard: 0, cast: 0, required: expedition.participants.length };
          if (expedition.round_tactic) {
            expeditionPanel.append(element("p", "skill-status", "ТАКТИКА РАУНДА · " + (expedition.round_tactic === "assault" ? "ШТУРМ (+20% урона)" : "ОБОРОНА (−35% урона от босса)")));
          } else if (expedition.is_participant && !expedition.is_downed) {
            expeditionPanel.append(element("p", "battle-meta", "Перед каждым раундом отряд выбирает общую тактику. Штурм усиливает удары, оборона снижает следующую контратаку Стража. При равенстве голосов выбирается оборона."));
            expeditionPanel.append(element("p", "skill-status", "ГОЛОСА · штурм " + votes.assault + " / оборона " + votes.guard + " · подано " + votes.cast + " из " + votes.required));
            [["assault","ВЫБРАТЬ ШТУРМ"],["guard","ВЫБРАТЬ ОБОРОНУ"]].forEach(([choice,label]) => {
              const button = element("button", "item-action-button", (votes.my_vote === choice ? "✓ " : "") + label);
              button.type = "button";
              button.disabled = Boolean(votes.locked) || expedition.is_downed;
              button.addEventListener("click", () => expeditionAction({ action: "tactic", choice }, button));
              expeditionPanel.append(button);
            });
          }
          if (expedition.is_participant && !expedition.is_downed) {
            const classSkills = {
              cyborg: ["taunt", "ПРОВОКАЦИЯ · ПРИНЯТЬ УДАР"],
              ninja: ["shadow_strike", "ТЕНЕВОЙ ВЫПАД · +50% СЛЕДУЮЩЕЙ АТАКИ"],
              psionic: ["group_pulse", "ПСИ-ИМПУЛЬС · ЛЕЧЕНИЕ ОТРЯДА"]
            };
            const ownMember = expedition.participants.find((member) => Number(member.id) === Number(state.me.player.id));
            const classSkill = classSkills[ownMember ? ownMember.hero : state.me.player.hero];
            expeditionPanel.append(element("p", "battle-meta", "ЛИЧНАЯ СПОСОБНОСТЬ КЛАССА · один раз за экспедицию."));
            if (expedition.my_class_skill_used) {
              expeditionPanel.append(element("p", "skill-status", "КЛАССОВАЯ СПОСОБНОСТЬ УЖЕ ИСПОЛЬЗОВАНА."));
            } else if (classSkill) {
              const classButton = element("button", "item-action-button", classSkill[1]);
              classButton.type = "button";
              classButton.addEventListener("click", () => expeditionAction({ action: "class_skill", choice: classSkill[0] }, classButton));
              expeditionPanel.append(classButton);
            }
            if (expedition.my_shadow_strike_ready) expeditionPanel.append(element("p", "skill-status", "ТЕНЕВОЙ ВЫПАД ГОТОВ К СЛЕДУЮЩЕЙ АТАКЕ."));
            if (expedition.taunt_target) {
              const tank = expedition.participants.find((member) => Number(member.id) === Number(expedition.taunt_target));
              expeditionPanel.append(element("p", "skill-status", "ПРОВОКАЦИЯ · следующая атака босса направлена на " + (tank ? tank.name : "Стража") + "."));
            }
            expeditionPanel.append(element("p", "battle-meta", expedition.my_support_used
              ? "КОМАНДНАЯ СПОСОБНОСТЬ УЖЕ ИСПОЛЬЗОВАНА В ЭТОЙ ЭКСПЕДИЦИИ."
              : "КОМАНДНАЯ СПОСОБНОСТЬ · каждый участник может применить её один раз за поход."));
            if (expedition.rally_bonus_pct) expeditionPanel.append(element("p", "skill-status", "БОЕВОЙ КЛИЧ · +" + expedition.rally_bonus_pct + "% урона до контратаки босса."));
            if (!expedition.my_support_used) {
              const rally = element("button", "item-action-button", "БОЕВОЙ КЛИЧ · +15% УРОНА ОТРЯДА");
              rally.type = "button";
              rally.addEventListener("click", () => expeditionAction({ action: "support", choice: "rally" }, rally));
              expeditionPanel.append(rally);
              expedition.participants.forEach((member) => {
                if (member.current_hp < member.hp || member.downed) {
                  const heal = element("button", "item-action-button", "ЛЕЧЕНИЕ · " + member.name + " (" + member.current_hp + "/" + member.hp + " HP)");
                  heal.type = "button";
                  heal.addEventListener("click", () => expeditionAction({ action: "support", choice: "heal:" + member.id }, heal));
                  expeditionPanel.append(heal);
                }
                if (!member.downed) {
                  const ward = element("button", "item-action-button", "ЗАЩИТНАЯ ПЕЧАТЬ · " + member.name);
                  ward.type = "button";
                  ward.addEventListener("click", () => expeditionAction({ action: "support", choice: "ward:" + member.id }, ward));
                  expeditionPanel.append(ward);
                }
              });
            }
          }
        } else expeditionPanel.append(element("p", "battle-meta", "Промежуточный хранитель преграждает путь к сердцу разлома."));
        if (expedition.boss_attack) expeditionPanel.append(element("p", "battle-notice", expedition.boss_attack + (expedition.last_boss_target_name ? " · цель: " + expedition.last_boss_target_name : "") + " · урон: " + expedition.last_boss_damage));
        expeditionPanel.append(element("p", "battle-meta", "Бонус к награде за решения отряда: +" + expedition.reward_bonus_pct + "%. Очерёдность хода: " + expedition.turn_name + "."));
        if (expedition.is_my_turn) {
          const attack = element("button", "primary-button", "АТАКОВАТЬ " + (expedition.enemy_name || "ПРОТИВНИКА").toUpperCase());
          attack.type = "button";
          attack.addEventListener("click", () => expeditionAction({ action: "attack" }, attack));
          expeditionPanel.append(attack);
        } else {
          expeditionPanel.append(element("p", "battle-meta", "Ожидаем ход участника: " + expedition.turn_name));
        }
        const retreat = element("button", "item-action-button secondary", "ОТСТУПИТЬ И ПРЕРВАТЬ ПОХОД");
        retreat.type = "button";
        retreat.addEventListener("click", () => {
          if (window.confirm("Прервать экспедицию? Награды за незавершённый поход не выдаются.")) expeditionAction({ action: "retreat" }, retreat);
        });
        expeditionPanel.append(retreat);
      }
    }
    container.append(expeditionPanel);

    const tradePanel = element("div", "social-panel");
    tradePanel.append(element("div", "eyebrow", "РЫНОК ИГРОКОВ"));
    tradePanel.append(element("h3", "", "Обмен предметами"));
    tradePanel.append(element("p", "battle-meta", "Выставляй предметы из сумки. Другой игрок может забрать открытое предложение. Экипированные вещи выставлять нельзя."));
    const select = element("select", "social-input");
    const placeholder = element("option", "", "Выбери предмет для предложения");
    placeholder.value = "";
    select.append(placeholder);
    social.tradeable_items.forEach((item) => {
      const option = element("option", "", item.name);
      option.value = item.id;
      select.append(option);
    });
    const offerButton = element("button", "primary-button", "ВЫСТАВИТЬ НА ОБМЕН");
    offerButton.type = "button";
    offerButton.disabled = !social.tradeable_items.length;
    offerButton.addEventListener("click", () => socialAction({ action: "offer", item: select.value }, offerButton, true));
    tradePanel.append(select, offerButton);
    const offers = element("div", "social-offers");
    social.offers.forEach((offer) => {
      const row = element("div", "social-offer");
      const copy = element("div", "item-copy");
      copy.append(element("strong", "", offer.item_name));
      copy.append(element("small", "", "Продавец: " + offer.seller_name + " · Код: " + offer.id));
      row.append(copy);
      const accept = element("button", "item-action-button", "ПОЛУЧИТЬ");
      accept.type = "button";
      accept.disabled = !offer.can_accept;
      accept.addEventListener("click", () => tradeAction({ action: "accept", offer_id: offer.id }, accept));
      row.append(accept);
      if (offer.can_cancel) {
        const cancel = element("button", "item-action-button secondary", "СНЯТЬ");
        cancel.type = "button";
        cancel.addEventListener("click", () => tradeAction({ action: "cancel", offer_id: offer.id }, cancel));
        row.append(cancel);
      }
      offers.append(row);
    });
    if (!social.offers.length) offers.append(element("p", "battle-meta", "Пока нет открытых предложений."));
    tradePanel.append(offers);
    container.append(tradePanel);
  }


  async function refreshSocial() {
    const [me, social] = await Promise.all([
      api("/api/v1/me"),
      api("/api/v1/social")
    ]);
    state.me = me;
    state.social = social;
    renderHeader();
    renderTab("social");
  }

  async function refreshWorldAction() {
    const [inventory, world, quests, story, battle] = await Promise.all([
      api("/api/v1/inventory"),
      api("/api/v1/world"),
      api("/api/v1/quests"),
      api("/api/v1/story"),
      api("/api/v1/battle")
    ]);
    state.inventory = inventory.items;
    state.world = world;
    state.quests = quests;
    state.story = story;
    state.battle = battle;
    renderHeader();
    renderTab(state.tab);
  }

  async function worldEventAction(button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/world-event/action", { method: "POST", body: { action: "contribute" } });
      state.social = result.social;
      await refreshSocial();
      $("section-content").prepend(element("p", "battle-notice",
        "Вклад принят: +" + result.result.score.toLocaleString("ru-RU") + " очков. Спасибо, путник!"));
    } catch (error) {
      const messages = {
        world_event_action_used: "Ты уже внёс вклад в это событие.",
        world_event_finished: "Региональное событие уже завершено.",
        player_not_found: "Персонаж не найден."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось внести вклад."));
      button.disabled = false;
    }
  }

  async function pvpAction(payload, button) {
    if (payload.action === "declare_war" || payload.action === "accept_war" ||
        payload.action === "decline_war" || payload.action === "war_attack") {
      const actionMap = { declare_war: "declare", accept_war: "accept", decline_war: "decline", war_attack: "attack" };
      const body = { action: actionMap[payload.action] };
      if (payload.action === "declare_war") {
        body.target_guild_id = payload.target_guild_id;
        body.territory_id = payload.territory_id;
      } else body.war_id = payload.war_id;
      if (button.disabled) return;
      button.disabled = true;
      try {
        const response = await api("/api/v1/guild-war/action", { method: "POST", body });
        state.social = response.social;
        renderTab("social");
      } catch (error) {
        const messages = {
          war_leader_only: "Объявлять войну могут только глава и офицеры.",
          territory_not_available: "Эта территория уже не принадлежит выбранной гильдии или недоступна.",
          territory_under_siege: "За эту территорию уже идёт война.",
          war_response_unavailable: "Ответ на этот вызов уже недоступен.",
          war_action_used: "Ты уже внёс боевой вклад в этой войне.",
          war_expired: "Время войны истекло. Обнови раздел."
        };
        window.alert(messages[error.message] || "Не удалось выполнить действие войны.");
        button.disabled = false;
      }
      return;
    }

    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/pvp/action", { method: "POST", body: payload });
      state.social = result.social;
      renderTab("social");
    } catch (error) {
      const messages = {
        duel_same_guild_required: "На дуэль можно вызвать только участника своей гильдии.",
        duel_already_active: "У одного из игроков уже есть незавершённая дуэль или вызов.",
        duel_response_unavailable: "Этот вызов уже недоступен.",
        duel_not_active: "Дуэль больше не активна.",
        not_your_duel_turn: "Сейчас ход соперника.",
        duel_skill_used: "Усиленный удар уже использован в этой дуэли.",
        not_duel_participant: "Ты не участвуешь в этой дуэли."
      };
      window.alert(messages[error.message] || "Не удалось выполнить действие дуэли. Обнови раздел и попробуй снова.");
      button.disabled = false;
    }
  }

  async function partyAction(payload, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const response = await api("/api/v1/party/action", { method: "POST", body: payload });
      state.social = response.social;
      await refreshSocial();
    } catch (error) {
      const messages = {
        player_not_found: "Персонаж не найден.",
        already_in_party: "Ты уже состоишь в отряде. Сначала покинь текущий.",
        party_not_found: "Отряд с таким кодом не найден или набор уже закрыт.",
        party_full: "В отряде уже четыре участника.",
        not_in_party: "Ты сейчас не состоишь в отряде.",
        invalid_party_code: "Код должен содержать шесть символов A–F или цифр.",
        party_code_unavailable: "Не удалось создать код приглашения. Попробуй ещё раз.",
        party_expedition_active: "Нельзя покинуть отряд, пока идёт сбор или активный поход. Лидер может отменить сбор, а во время боя нужно отступить."
      };
      window.alert(messages[error.message] || "Не удалось выполнить действие с отрядом.");
      button.disabled = false;
    }
  }

  async function friendAction(payload, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      await api("/api/v1/friends/action", { method: "POST", body: payload });
      await refreshSocial();
    } catch (error) {
      const messages = {
        friendship_already_exists: "Заявка уже существует или вы уже друзья.",
        friend_request_not_found: "Заявка не найдена или уже обработана.",
        players_not_friends: "Личные сообщения доступны только друзьям.",
        friend_not_found: "Игрок не найден в списке друзей."
      };
      window.alert(messages[error.message] || "Не удалось выполнить действие.");
      button.disabled = false;
    }
  }

  async function friendChat(player, panel) {
    try {
      const response = await api("/api/v1/friends/action", { method: "POST", body: { action: "read", target_id: player.user_id } });
      const old = panel.querySelector(".friend-chat");
      if (old) old.remove();
      const chat = element("div", "friend-chat social-panel");
      chat.append(element("div", "eyebrow", "ЛИЧНЫЙ ЧАТ · " + player.name));
      const transcript = element("div", "social-offers");
      (response.result.messages || []).forEach((message) => {
        const line = element("div", "social-offer");
        line.append(element("p", "battle-meta", (message.from_me ? "ТЫ: " : player.name + ": ") + message.body));
        transcript.append(line);
      });
      if (!(response.result.messages || []).length) transcript.append(element("p", "battle-meta", "Пока нет сообщений. Начни разговор."));
      const input = element("textarea", "social-input");
      input.maxLength = 500;
      input.placeholder = "Сообщение · до 500 символов";
      const send = element("button", "primary-button", "ОТПРАВИТЬ");
      send.type = "button";
      send.addEventListener("click", async () => {
        if (send.disabled) return;
        send.disabled = true;
        try {
          await api("/api/v1/friends/action", { method: "POST", body: { action: "send", target_id: player.user_id, message: input.value } });
          await friendChat(player, panel);
        } catch (error) {
          window.alert(error.message === "invalid_private_message" ? "Сообщение не должно быть пустым или длиннее 500 символов." : "Не удалось отправить сообщение.");
          send.disabled = false;
        }
      });
      chat.append(transcript, input, send);
      panel.append(chat);
    } catch (_) {
      window.alert("Не удалось открыть личный чат.");
    }
  }

  async function matchmakingAction(payload, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const response = await api("/api/v1/matchmaking/action", { method: "POST", body: payload });
      state.social = response.social;
      await refreshSocial();
    } catch (error) {
      const messages = {
        already_in_party: "Сначала покинь текущий отряд.",
        already_queued: "Ты уже ищешь отряд с другими параметрами.",
        match_already_found: "Отряд уже найден. Открой раздел сообщества.",
        player_not_found: "Персонаж не найден."
      };
      window.alert(messages[error.message] || "Не удалось выполнить подбор отряда.");
      button.disabled = false;
    }
  }

  async function partyExpeditionAction(payload, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const response = await api("/api/v1/party-expedition/action", { method: "POST", body: payload });
      state.social = response.social;
      await refreshSocial();
    } catch (error) {
      const messages = {
        not_in_party: "Сначала вступи в свободный отряд.",
        party_leader_only: "Начать поход может только лидер отряда.",
        expedition_exists: "У отряда уже есть незавершённая экспедиция.",
        expedition_needs_two: "Для похода нужны минимум два участника.",
        expedition_not_found: "Экспедиция не найдена.",
        expedition_not_recruiting: "Сбор уже завершён.",
        expedition_not_recruiting: "Набор в экспедицию уже закрыт.",
        already_in_expedition: "Ты уже участвуешь в этом походе.",
        expedition_party_full: "В экспедиции максимум четыре участника.",
        not_your_expedition_turn: "Сейчас ход другого участника.",
        expedition_support_used: "Ты уже использовал классовую поддержку в этом походе.",
        class_skill_mismatch: "Эта способность доступна только классу Хранитель.",
        expedition_wrong_stage: "Это действие недоступно на текущем этапе."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось выполнить действие экспедиции."));
      button.disabled = false;
    }
  }

  async function socialAction(payload, button, isTrade = false) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      await api(isTrade ? "/api/v1/trade/action" : "/api/v1/guild/action", { method: "POST", body: payload });
      await refreshSocial();
    } catch (error) {
      const messages = {
        invalid_guild_name: "Название должно содержать 3–24 допустимых символа.",
        guild_name_taken: "Такое название уже занято.",
        already_in_guild: "Ты уже состоишь в гильдии.",
        guild_not_found: "Гильдия с таким кодом не найдена.",
        guild_full: "В гильдии уже 20 участников.",
        leader_must_transfer: "Глава должен передать руководство перед выходом.",
        not_in_guild: "Сначала вступи в гильдию.",
        invalid_message: "Сообщение пустое или слишком длинное.",
        insufficient_credits: "Недостаточно кредитов для такого взноса.",
        invalid_contribution: "Выбери один из предложенных размеров взноса.",
        guild_treasury_insufficient: "В казне недостаточно средств для улучшения.",
        guild_upgrade_level_required: "Сначала повысь уровень гильдии.",
        guild_upgrade_maxed: "Это улучшение уже достигло максимального ранга.",
        invalid_guild_upgrade: "Неизвестное улучшение гильдии.",
        cannot_manage_self: "Нельзя менять собственную должность этим действием.",
        cannot_manage_leader: "Главу гильдии нельзя понизить или исключить.",
        leader_only: "Назначать и снимать офицеров может только глава.",
        already_officer: "Этот участник уже офицер.",
        not_officer: "У участника нет должности офицера.",
        insufficient_guild_permissions: "Недостаточно полномочий для этого действия.",
        guild_member_not_found: "Участник больше не состоит в этой гильдии.",
        item_not_owned: "Этого предмета больше нет в сумке.",
        item_equipped: "Сними предмет перед выставлением на обмен.",
        trade_offer_exists: "Этот предмет уже выставлен. Сначала сними текущее предложение.",
        not_offer_owner: "Снять предложение может только его автор.",
        offer_unavailable: "Предложение уже закрыто.",
        buyer_already_owns_item: "У покупателя уже есть такой предмет."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Действие не выполнено."));
      button.disabled = false;
    }
  }

  async function worldBossAction(button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/world-boss/action", { method: "POST", body: { action: "attack" } });
      state.social = result.social;
      await refreshSocial();
      const message = result.result.outcome === "victory"
        ? "Сокрушительный удар! Мировой босс повержен, награды распределены между участниками."
        : "Удар нанесён: " + result.result.damage.toLocaleString("ru-RU") + " урона. Осталось HP: " + result.result.remaining_hp.toLocaleString("ru-RU") + ".";
      $("section-content").prepend(element("p", "battle-notice", message));
    } catch (error) {
      const messages = {
        world_boss_action_used: "Ты уже атаковал мирового босса на этой неделе.",
        world_boss_finished: "Это мировое событие уже завершено.",
        player_not_found: "Персонаж не найден."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось атаковать мирового босса."));
      button.disabled = false;
    }
  }

  async function coopAction(action, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/coop/action", { method: "POST", body: { action } });
      state.social = result.social;
      await refreshSocial();
      if (result.result.outcome === "vote_pending") {
        $("section-content").prepend(element("p", "battle-notice", "Голос учтён: " + result.result.votes_cast + " из " + result.result.votes_required + ". Остальные участники должны проголосовать; выбор можно изменить до завершения голосования."));
      } else if (result.result.outcome === "victory") {
        $("section-content").prepend(element("p", "battle-notice", "Победа отряда! Награда начислена всем участникам."));
      }
    } catch (error) {
      const messages = {
        coop_battle_exists: "У гильдии уже есть активный бой.",
        coop_battle_not_found: "Сейчас нет отряда для вступления.",
        not_your_coop_turn: "Сейчас ход другого участника.",
        already_joined: "Ты уже в этом отряде.",
        coop_party_full: "Отряд уже заполнен."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось выполнить действие совместного боя."));
      button.disabled = false;
    }
  }

  async function expeditionAction(payload, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/expedition/action", { method: "POST", body: payload });
      state.social = result.social;
      await refreshSocial();
      if (result.result.outcome === "victory") {
        $("section-content").prepend(element("p", "battle-notice", "Экспедиция завершена! Общие награды начислены участникам и гильдии."));
      } else if (result.result.outcome === "defeat") {
        $("section-content").prepend(element("p", "battle-notice", "Отряд пал. Награды не начислены; павшие герои восстановились до 25% здоровья."));
      }
    } catch (error) {
      const messages = {
        expedition_exists: "У гильдии уже есть незавершённая экспедиция.",
        expedition_not_found: "Экспедиция больше недоступна.",
        expedition_needs_two: "Для похода нужны минимум два участника.",
        expedition_party_full: "В отряде уже четыре участника.",
        already_in_expedition: "Ты уже состоишь в этом отряде.",
        not_your_expedition_turn: "Сейчас ход другого участника.",
        expedition_wrong_stage: "Сначала завершите предыдущий этап.",
        expedition_not_active: "Экспедиция сейчас не активна.",
        expedition_player_down: "Герой выбыл из боя. Дождись исхода экспедиции.",
        expedition_tactic_vote_required: "Сначала каждый участник отряда должен выбрать тактику раунда.",
        expedition_tactic_locked: "Тактика этого раунда уже утверждена отрядом.",
        expedition_support_used: "Ты уже использовал командную способность в этой экспедиции.",
        expedition_class_skill_used: "Личная способность класса уже использована в этой экспедиции.",
        class_skill_mismatch: "Эта способность недоступна твоему классу.",
        invalid_expedition_target: "Выбранный союзник не состоит в отряде.",
        expedition_target_downed: "На павшего союзника сначала нужно применить лечение."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось выполнить действие экспедиции."));
      button.disabled = false;
      await refreshSocial();
    }
  }

  async function tradeAction(payload, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/trade/action", { method: "POST", body: payload });
      state.inventory = result.items;
      state.social = result.social;
      renderTab("social");
    } catch (error) {
      $("section-content").prepend(element("p", "battle-meta battle-notice", "Обмен не состоялся: " + error.message));
      button.disabled = false;
    }
  }

  function renderCrafting(container) {
    container.append(element("p", "battle-meta", "Мастерская Бездны · Создавай экипировку из трофеев Башни, а затем усиливай найденное или созданное оружие и броню до III уровня."));
    const recipeHeading = element("div", "forge-section-heading");
    recipeHeading.append(element("h3", "", "⚒ Создание экипировки"));
    container.append(recipeHeading);
    const list = element("div", "skill-tree-list");
    state.crafting.forEach((recipe) => {
      const card = element("article", "skill-node " + (recipe.can_craft ? "available" : "locked"));
      card.append(element("h3", "", recipe.name));
      card.append(element("span", "rarity-label rarity-label-" + (recipe.rarity || "common"), recipe.rarity_label || "ОБЫЧНЫЙ"));
      card.append(element("p", "battle-meta", recipe.description));
      const materials = element("div", "craft-materials");
      recipe.materials.forEach((material) => {
        const enough = material.owned >= material.required;
        const materialRow = element("div", "craft-material " + (enough ? "enough" : ""));
        materialRow.append(element("span", "", material.name + " · " + material.owned + "/" + material.required));
        materialRow.append(element("small", "rarity-label rarity-label-" + (material.rarity || "common"), material.rarity_label || "ОБЫЧНЫЙ"));
        materials.append(materialRow);
      });
      card.append(materials);
      const stats = [];
      if (recipe.stats.damage) stats.push("Урон +" + recipe.stats.damage);
      if (recipe.stats.armor) stats.push("Защита +" + recipe.stats.armor);
      if (recipe.owned) stats.push("Уже создано / имеется");
      card.append(element("small", "skill-bonus", stats.join(" · ")));
      if (recipe.owned) card.append(element("span", "skill-status", "УЖЕ ЕСТЬ"));
      else {
        const button = element("button", "primary-button", recipe.can_craft ? "СОЗДАТЬ" : "НЕ ХВАТАЕТ МАТЕРИАЛОВ");
        button.type = "button";
        button.disabled = !recipe.can_craft;
        button.addEventListener("click", () => craftAction(recipe.id, button));
        card.append(button);
      }
      list.append(card);
    });
    container.append(list);

    const upgradeHeading = element("div", "forge-section-heading forge-upgrade-heading");
    upgradeHeading.append(element("h3", "", "✦ Закалка и усиление"));
    upgradeHeading.append(element("span", "forge-level-cap", "МАКС. III"));
    container.append(upgradeHeading);
    if (!state.upgrades.length) {
      container.append(element("div", "battle-empty", "Пока нечего улучшать. Создай оружие или броню либо найди экипировку в Башне."));
      return;
    }
    const upgrades = element("div", "skill-tree-list");
    state.upgrades.forEach((item) => {
      const card = element("article", "skill-node " + (item.can_upgrade ? "available" : "locked"));
      const top = element("div", "skill-node-top");
      const equipmentTypeLabels = { weapon: "ОРУЖИЕ", armor: "БРОНЯ", helmet: "ШЛЕМ", shield: "ЩИТ", gloves: "ПЕРЧАТКИ", boots: "САПОГИ", ring: "КОЛЬЦО", amulet: "АМУЛЕТ", artifact: "АРТЕФАКТ" };
      top.append(element("span", "", equipmentTypeLabels[item.type] || "ЭКИПИРОВКА"));
      top.append(element("span", "", item.maxed ? "МАКСИМУМ" : "УСИЛЕНИЕ " + item.level + "/3"));
      card.append(top);
      card.append(element("h3", "", item.name));
      const progress = element("div", "forge-level-track");
      for (let level = 1; level <= 3; level++) {
        progress.append(element("span", level <= item.level ? "filled" : ""));
      }
      card.append(progress);
      const formatUpgradeStats = (stats) => {
        if (!stats) return String(item.current_stat);
        const parts = [];
        if (stats.damage) parts.push("Урон " + stats.damage);
        if (stats.armor) parts.push("Защита " + stats.armor);
        return parts.join(" · ") || "Без изменений";
      };
      const currentStatsText = item.current_stats ? formatUpgradeStats(item.current_stats) : item.stat_name + ": " + item.current_stat;
      const nextStatsText = item.next_stats ? formatUpgradeStats(item.next_stats) : String(item.next_stat);
      card.append(element("p", "battle-meta", currentStatsText + (item.maxed ? " · максимальный уровень" : " → " + nextStatsText)));
      const materials = element("div", "craft-materials");
      item.materials.forEach((material) => {
        const enough = material.owned >= material.required;
        materials.append(element("div", "craft-material " + (enough ? "enough" : ""), material.name + " · " + material.owned + "/" + material.required));
      });
      card.append(materials);
      if (item.maxed) {
        card.append(element("span", "skill-status", "✓ ЭКИПИРОВКА МАКСИМАЛЬНО УСИЛЕНА"));
      } else {
        const button = element("button", "primary-button", item.can_upgrade ? "УСИЛИТЬ ДО " + item.next_level + " УРОВНЯ" : "НЕ ХВАТАЕТ МАТЕРИАЛОВ");
        button.type = "button";
        button.disabled = !item.can_upgrade;
        button.addEventListener("click", () => upgradeAction(item.id, button));
        card.append(button);
      }
      upgrades.append(card);
    });
    container.append(upgrades);
  }

  async function craftAction(recipe, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/crafting/craft", { method: "POST", body: { recipe } });
      state.crafting = result.recipes;
      state.upgrades = result.upgrades;
      state.inventory = result.items;
      renderTab("crafting");
    } catch (error) {
      const messages = {
        materials_missing: "Материалов пока недостаточно.",
        already_owned: "Этот предмет уже есть в сумке."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось создать предмет."));
      renderTab("crafting");
    }
  }

  async function upgradeAction(item, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/crafting/upgrade", { method: "POST", body: { item } });
      state.crafting = result.recipes;
      state.upgrades = result.upgrades;
      state.inventory = result.items;
      renderTab("crafting");
    } catch (error) {
      const messages = {
        materials_missing: "Для следующего уровня не хватает материалов.",
        equipment_not_owned: "Эта экипировка больше не находится в сумке.",
        upgrade_max_level: "У этой вещи уже максимальный уровень."
      };
      $("section-content").prepend(element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось усилить экипировку."));
      renderTab("crafting");
    }
  }

  function renderSkills(container) {
    const tree = state.skills;
    const intro = element("div", "skill-tree-intro");
    intro.append(element("div", "eyebrow", "ПУТЬ " + tree.class_name.toUpperCase()));
    intro.append(element("h3", "", "Очки развития: " + tree.points_available));
    intro.append(element("p", "battle-meta", "Каждые два уровня дают одно очко. Сначала открой базовую ветвь, затем на 8 уровне выбери одну из двух специализаций. Выбор постоянный."));
    container.append(intro);

    if (tree.core_complete) {
      const specPanel = element("div", "specialization-panel");
      specPanel.append(element("div", "eyebrow", "ПУТЬ СПЕЦИАЛИСТА"));
      const selected = (tree.specializations || []).find((spec) => spec.selected);
      if (selected) {
        specPanel.append(element("h3", "", "✦ " + selected.name));
        specPanel.append(element("p", "battle-meta", selected.description + " · Специализация выбрана и закреплена."));
      } else {
        specPanel.append(element("h3", "", "Выбери свою специализацию"));
        specPanel.append(element("p", "battle-meta", "Первый изученный навык специализации закрепит этот путь. Вторую ветвь после выбора открыть нельзя."));
        (tree.specializations || []).forEach((spec) => {
          const option = element("div", "specialization-option");
          option.append(element("strong", "", spec.name));
          option.append(element("small", "", spec.description));
          specPanel.append(option);
        });
      }
      container.append(specPanel);
    }

    const list = element("div", "skill-tree-list");
    const selected = tree.chosen_specialization;
    const visibleSkills = tree.skills.filter((skill) => {
      if (skill.branch === "core") return true;
      if (selected) return skill.branch === selected;
      return skill.level === 8;
    });
    visibleSkills.forEach((skill, index) => {
      const card = element("article", "skill-node " + skill.status + (skill.branch !== "core" ? " specialization-node" : ""));
      const top = element("div", "skill-node-top");
      top.append(element("span", "skill-node-index", "0" + (index + 1)));
      top.append(element("span", "skill-node-level", "ТРЕБУЕТСЯ УР. " + skill.level));
      card.append(top);
      if (skill.specialization_name) card.append(element("div", "eyebrow", "СПЕЦИАЛИЗАЦИЯ · " + skill.specialization_name.toUpperCase()));
      card.append(element("h3", "", skill.name));
      card.append(element("p", "battle-meta", skill.description));
      const bonuses = [];
      if (skill.hp) bonuses.push("+" + skill.hp + " HP");
      if (skill.damage) bonuses.push("+" + skill.damage + " атаки");
      if (skill.armor) bonuses.push("+" + skill.armor + " защиты");
      card.append(element("small", "skill-bonus", bonuses.join(" · ")));
      if (skill.learned) {
        card.append(element("span", "skill-status", "✓ ИЗУЧЕНО"));
      } else {
        const label = skill.branch !== "core" && !selected && skill.can_learn ? "ВЫБРАТЬ ПУТЬ" : "ИЗУЧИТЬ НАВЫК";
        const button = element("button", "primary-button", skill.can_learn ? label : skill.status === "locked" ? "ЕЩЁ НЕ ДОСТУПЕН" : "НЕТ ОЧКОВ");
        button.type = "button";
        button.disabled = !skill.can_learn;
        button.addEventListener("click", () => learnSkillAction(skill.id, button));
        card.append(button);
      }
      list.append(card);
    });
    container.append(list);
  }

  async function learnSkillAction(skillId, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const result = await api("/api/v1/skills/learn", { method: "POST", body: { skill: skillId } });
      state.skills = result.tree;
      state.me.player = result.player;
      renderHeader();
      renderTab("skills");
    } catch (error) {
      const messages = {
        no_skill_points: "Пока нет свободных очков развития.",
        level_too_low: "Для этого навыка нужен более высокий уровень.",
        skill_prerequisite: "Сначала изучи предыдущий навык ветки.",
        skill_already_learned: "Этот навык уже изучен.",
        specialization_locked: "Ты уже выбрал другую специализацию. Изменить путь нельзя."
      };
      const notice = element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось изучить навык. Обнови данные.");
      $("section-content").prepend(notice);
      renderTab("skills");
    }
  }

  function renderTab(tab) {
    state.tab = tab;
    if (!state.initialized && tab !== "character") {
      const waiting = $("section-content");
      waiting.replaceChildren(element("p", "battle-meta", "Игровые разделы ещё загружаются. Первый экран героя уже доступен."));
      const retry = element("button", "primary-button", "ПОВТОРИТЬ ЗАГРУЗКУ");
      retry.type = "button";
      retry.addEventListener("click", load);
      waiting.append(retry);
      return;
    }
    const titles = { character: "Путник", skills: "Дерево навыков", crafting: "Мастерская", social: "Гильдия и торговля", inventory: "Инвентарь", shop: "Лавка Бездны", world: "Мир Бездны", quests: "Журнал заданий", story: "Хроники Бездны", battle: "Сражение", feedback: "Обратная связь", guide: "Инструкция игрока" };
    $("section-title").textContent = titles[tab];
    const container = $("section-content");
    container.replaceChildren();
    ({ character: renderCharacter, skills: renderSkills, crafting: renderCrafting, social: renderSocial, inventory: renderInventory, shop: renderShop, world: renderWorld, quests: renderQuests, story: renderStory, battle: renderBattle, feedback: renderFeedback, guide: renderGuide })[tab](container);
    document.querySelectorAll(".nav-button").forEach((button) => {
      const isActive = button.dataset.tab === tab;
      button.classList.toggle("active", isActive);
      if (isActive) {
        button.setAttribute("aria-current", "page");
        // Keep the selected tab visible without starting a costly smooth-scroll animation.
        button.scrollIntoView({ behavior: "instant", block: "nearest", inline: "nearest" });
      } else {
        button.removeAttribute("aria-current");
      }
    });
  }

  function createBattleRequestId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2) + "-" + Math.random().toString(36).slice(2);
  }

  async function battleAction(action, button) {
    if (button.disabled) return;
    if (state.battleRequest && state.battleRequest.action !== action) {
      state.battleNotice = "Предыдущее действие ещё не подтверждено. Повтори его, чтобы безопасно завершить запрос.";
      renderTab("battle");
      return;
    }
    if (!state.battleRequest) {
      state.battleRequest = { action, requestId: createBattleRequestId() };
    }
    const requestId = state.battleRequest.requestId;
    document.querySelectorAll(".battle-action-button, .primary-button").forEach((item) => { item.disabled = true; });
    state.battleNotice = "";
    try {
      const result = await api("/api/v1/battle/action", {
        method: "POST",
        body: { action, request_id: requestId }
      });
      state.battleRequest = null;
      const messages = {
        active: "Ход выполнен. Состояние боя сохранено.",
        victory: result.awarded
          ? (result.winter_boss
            ? "Сердце зимы повержено! Получено " + result.xp_reward + " XP и " + result.reward + " кредитов."
            : "Победа! Получено " + (result.xp_reward ?? result.xp ?? 0) + " XP и " + (result.reward ?? result.credits ?? 0) + " кредитов.") +
            (result.loot_tier ? " Класс добычи: " + ({ common: "обычный", uncommon: "улучшенный", rare: "редкий" }[result.loot_tier] || result.loot_tier) + "." : "") +
            (result.material ? " Материал: " + ({ scrap_metal: "металлолом", beast_hide: "шкура чудовища", abyss_crystal: "кристалл Бездны" }[result.material] || result.material) + "." : "") +
            (Array.isArray(result.reward_items) ? " " + result.reward_items.map((item) => item.name + (item.quantity > 1 ? " ×" + item.quantity : "")).join(" · ") + "." : "")
          : "Победа уже была засчитана ранее.",
        defeat: result.winter_boss
          ? "Ты пал, но Сердце зимы осталось в ледяном зале. Восстановись и попробуй снова."
          : "Поражение. Бой завершён.",
        escaped: result.winter_boss
          ? "Ты отступил. Сердце зимы можно вызвать снова после подготовки."
          : "Ты покинул сражение."
      };
      state.battleNotice = messages[result.outcome] || "";
      if (result.world_encounter) state.tab = "world";
      const refreshes = [api("/api/v1/me"), api("/api/v1/battle")];
      const inventoryIndex = result.outcome === "victory" ? refreshes.push(api("/api/v1/inventory")) - 1 : -1;
      const worldIndex = result.world_encounter ? refreshes.push(api("/api/v1/world")) - 1 : -1;
      const refreshed = await Promise.all(refreshes);
      state.me = refreshed[0];
      state.battle = refreshed[1];
      if (inventoryIndex >= 0) state.inventory = refreshed[inventoryIndex].items;
      if (worldIndex >= 0) state.world = refreshed[worldIndex];
      renderHeader();
      renderTab(state.tab);
    } catch (error) {
      const messages = {
        skill_on_cooldown: "Навык ещё перезаряжается.",
        no_potions: "В инвентаре нет зелий здоровья.",
        hp_full: "Здоровье уже полностью восстановлено.",
        tower_completed: "Башня уже пройдена.",
        duplicate_in_progress: "Запрос ещё обрабатывается. Повтори то же действие через несколько секунд.",
        stale_position_or_move_rejected: "Состояние изменилось. Обнови данные."
      };
      if (["skill_on_cooldown", "no_potions", "hp_full", "tower_completed", "invalid_action", "invalid_request_id", "action_failed"].includes(error.message)) {
        state.battleRequest = null;
      }
      state.battleNotice = messages[error.message] || "Не удалось подтвердить действие. Повтори то же действие, чтобы проверить результат без повторного хода.";
      state.battle = await api("/api/v1/battle");
      renderTab("battle");
    }
  }



  async function storyChoice(choice, button) {
    if (button.disabled) return;
    document.querySelectorAll(".story-choice-button").forEach((choiceButton) => { choiceButton.disabled = true; });
    try {
      const result = await api("/api/v1/story/choice", {
        method: "POST",
        body: { choice }
      });
      state.story = result.story;
      state.me.player = result.player;
      if (result.battle) {
        state.battle = result.battle;
        state.tab = "battle";
      }
      renderHeader();
      renderTab(state.tab);
    } catch (error) {
      const messages = {
        choice_unavailable: "Этот выбор уже сделан или больше недоступен.",
        tower_completed: "Башня уже пройдена.",
        player_not_found: "Персонаж не найден."
      };
      const notice = element("p", "battle-meta battle-notice", messages[error.message] || "Не удалось сохранить выбор. Обнови данные и попробуй снова.");
      $("section-content").prepend(notice);
      document.querySelectorAll(".story-choice-button").forEach((choiceButton) => { choiceButton.disabled = false; });
    }
  }

  async function shopAction(action, item, button) {
    if (button.disabled) return;
    document.querySelectorAll(".shop-actions button").forEach((itemButton) => { itemButton.disabled = true; });
    try {
      const result = await api("/api/v1/shop/action", {
        method: "POST",
        body: { action, item }
      });
      state.me.player = result.player;
      state.inventory = result.items;
      state.shop = result.catalog;
      renderHeader();
      renderTab("shop");
    } catch (error) {
      const messages = {
        insufficient_credits: "Недостаточно кредитов для покупки.",
        already_owned: "Этот предмет уже есть в инвентаре.",
        item_not_owned: "Этого предмета нет в инвентаре.",
        unknown_shop_item: "Предмет больше не продаётся."
      };
      const notice = element("p", "battle-meta battle-notice", messages[error.message] || "Операция не выполнена. Обнови данные и попробуй снова.");
      $("section-content").prepend(notice);
      document.querySelectorAll(".shop-actions button").forEach((itemButton) => { itemButton.disabled = false; });
    }
  }

  async function changeEquipment(action, item, button) {
    if (button.disabled) return;
    button.disabled = true;
    try {
      const body = action === "equip" ? { action, item } : { action };
      const result = await api("/api/v1/equipment", { method: "POST", body });
      state.inventory = result.items;
      renderTab("inventory");
    } catch (error) {
      const notice = element("p", "battle-meta", "Не удалось изменить экипировку. Проверь наличие предмета и обнови данные.");
      $("section-content").append(notice);
      button.disabled = false;
    }
  }

  async function worldAction(action, button, choice = null) {
    if (button.disabled) return;
    button.disabled = true;
    state.worldNotice = "";
    try {
      const body = choice === null ? { action } : { action, choice };
      const response = await api("/api/v1/world/action", { method: "POST", body });
      const result = response.result;
      state.me.player = response.player;
      if (result.status === "world_battle") {
        state.battle = response.battle;
        state.tab = "battle";
        state.battleNotice = result.message;
      }
      if (result.status === "quest_offer") {
        state.questOffer = { action, message: result.message, choices: result.choices || [] };
      } else if (["marta", "scout", "keeper", "mire", "cartographer"].includes(action)) {
        state.questOffer = null;
      }
      const lootNotice = result.loot_tier_label ? " · Класс добычи: " + result.loot_tier_label.toLowerCase() : "";
      const materialNames = { scrap_metal: "металлолом", beast_hide: "шкура чудовища", abyss_crystal: "кристалл Бездны", echo_fragment: "Осколок Эха", standard_bearer_mark: "Знак Последнего знаменосца" };
      const materialQuantity = Math.max(1, Number(result.material_quantity) || 1);
      const materialSuffix = materialQuantity > 1 ? " ×" + materialQuantity : "";
      const materialNotice = result.material ? " Получен материал: " + (materialNames[result.material] || result.material) + materialSuffix + "." : "";
      const bonusNotice = result.bonus_name ? " Дополнительная находка: " + displayItemName(result.bonus_name) +
        (result.bonus_quantity > 1 ? " ×" + result.bonus_quantity : "") + "." : "";
      const winterShardNotice = result.shards ? " ❄️ Снежный осколок ×" + result.shards + "." : "";
      state.worldNotice = result.message + (result.xp ? " Получено: " + result.xp + " XP и " + result.credits + " кредитов." : "") + lootNotice + materialNotice + bonusNotice + winterShardNotice;
      await refreshWorldAction();
    } catch (error) {
      const messages = {
        event_unavailable: "Это событие уже завершено или недоступно.",
        marta_not_here: "Марты здесь нет.",
        invalid_world_action: "Это действие недоступно.",
        invalid_event_choice: "Такой вариант выбора больше недоступен.",
        npc_not_here: "Этот персонаж находится в другой области.",
        dialogue_unavailable: "Эта тема разговора больше недоступна.",
        relationship_too_low: "Персонаж пока не готов говорить об этом. Сначала укрепи доверие.",
        winter_campaign_locked: "Сначала заверши поручение «Следы ледяного дозора».",
        winter_event_inactive: "Зимнее событие завершено. Награды и прогресс сохранены.",
        winter_merchant_unavailable: "Торговец доступен только у пробуждённого зимнего святилища.",
        insufficient_snowflake_shards: "Не хватает снежных осколков для этого обмена.",
        winter_item_already_owned: "Этот уникальный предмет уже находится в твоём рюкзаке.",
        winter_campaign_waiting: "Все доступные главы завершены. Следующая откроется в свой день.",
        winter_chapter_not_started: "Сначала начни эту главу у зимнего маяка.",
        winter_chapter_location_missing: "Сначала исследуй координаты, указанные в текущей главе.",
        winter_boss_locked: "Сначала заверши тринадцатую главу и дождись четырнадцатого дня.",
        winter_boss_location_missing: "Сначала исследуй ледяной зал на координатах (1, −8).",
        winter_boss_already_defeated: "Сердце зимы уже повержено.",
        winter_boss_not_here: "Врата источника находятся в другой местности.",
        winter_final_boss_required: "Сначала победи Сердце зимы, затем забери награду четырнадцатой главы.",
        bearer_locked: "Сначала заверши главу «Эхо за пределами Бездны».",
        bearer_not_at_heart: "След знаменосца открывается у Сердца зимы.",
        bearer_not_at_rendezvous: "Последний знаменосец находится в другой местности.",
        bearer_not_started: "Сначала начни главу у Сердца зимы.",
        bearer_location_missing: "Сначала осмотри найденное место.",
        bearer_evidence_missing: "Сначала встреться со знаменосцем и задай вопрос.",
        bearer_already_rewarded: "Знак знаменосца уже получен."
      };
      state.worldNotice = messages[error.message] || "Не удалось выполнить действие. Обнови данные и попробуй снова.";
      state.world = await api("/api/v1/world");
      renderTab("world");
    }
  }

  async function moveWorld(direction, button) {
    if (button.disabled || !state.world) return;
    document.querySelectorAll(".world-move-button").forEach((item) => { item.disabled = true; });
    try {
      await api("/api/v1/world/move", {
        method: "POST",
        body: {
          direction,
          x: state.world.position.x,
          y: state.world.position.y
        }
      });
      // Movement changes only the map state. Avoid reloading every game
      // endpoint (inventory, shop, guilds, skills, story, etc.) on each tile.
      state.world = await api("/api/v1/world");
      renderTab("world");
    } catch (error) {
      if (error.message === "stale_position_or_move_rejected") {
        state.world = await api("/api/v1/world");
        renderTab("world");
        return;
      }
      const message = error.message === "region_locked"
        ? "🔒 Путь закрыт. Выполни указанное поручение, чтобы открыть эту область."
        : "Не удалось переместиться. Обнови данные и попробуй снова.";
      const notice = element("p", "battle-meta", message);
      $("section-content").append(notice);
      document.querySelectorAll(".world-move-button").forEach((item) => { item.disabled = false; });
    }
  }

  async function load() {
    if (!tg || !tg.initData) {
      show("outside");
      return;
    }
    const firstLoad = !state.me;
    if (firstLoad) show("loading");
    try {
      tg.ready();
      tg.expand();

      // Authenticate and render the hero first. Optional game sections must
      // never keep a player stuck on the opening loader.
      state.me = await api("/api/v1/me");
      renderHeader();
      show("game");
      if (!state.initialized) renderTab("character");

      const [inventory, shop, world, quests, skills, crafting, social, story, battle] = await Promise.all([
        api("/api/v1/inventory"),
        api("/api/v1/shop"),
        api("/api/v1/world"),
        api("/api/v1/quests"),
        api("/api/v1/skills"),
        api("/api/v1/crafting"),
        api("/api/v1/social"),
        api("/api/v1/story"),
        api("/api/v1/battle")
      ]);
      state.inventory = inventory.items;
      state.shop = shop.catalog;
      state.world = world;
      state.quests = quests;
      state.skills = skills;
      state.crafting = crafting.recipes;
      state.upgrades = crafting.upgrades || [];
      state.social = social;
      state.story = story;
      state.battle = battle;
      state.initialized = true;
      startNewYearWatcher();
      if (state.me.promo_access && state.me.promo_access.is_creator) {
        try { await refreshPromoCodes(); } catch (_) { state.promoCodes = []; }
      }
      renderHeader();
      renderTab(state.tab);

      // Avatar images are optional decoration and load after the game is ready.
      if (firstLoad) {
        loadAvatars()
          .then(() => renderHeader())
          .catch(() => {
            // The game remains usable when avatar metadata is unavailable.
          });
      }
    } catch (error) {
      if (!state.me) {
        $("error-message").textContent = error.message === "player_not_found"
          ? "Для этого Telegram-аккаунта не найден существующий персонаж. Создание нового персонажа через Mini App отключено."
          : error.message === "request_timeout"
            ? "Сервер отвечает слишком долго. Проверь соединение и нажми «Повторить»."
            : "Не удалось подтвердить Telegram или получить данные. Закрой Mini App и открой его снова из игры.";
        show("error");
        return;
      }

      // The hero screen stays usable even if a secondary endpoint is slow.
      const content = $("section-content");
      content.append(element("p", "battle-meta", error.message === "request_timeout"
        ? "Часть игровых разделов отвечает слишком долго. Герой уже загружен — повтори загрузку разделов."
        : "Герой загружен, но не все игровые разделы удалось получить. Повтори загрузку."));
      const retry = element("button", "primary-button", "ПОВТОРИТЬ ЗАГРУЗКУ РАЗДЕЛОВ");
      retry.type = "button";
      retry.addEventListener("click", load);
      content.append(retry);
    }
  }

  document.querySelectorAll(".nav-button").forEach((button) => {
    button.addEventListener("click", () => renderTab(button.dataset.tab));
  });
  $("player-avatar").addEventListener("click", openAvatarManager);
  $("avatar-modal-close").addEventListener("click", closeAvatarManager);
  $("avatar-modal").addEventListener("click", (event) => {
    if (event.target === $("avatar-modal")) closeAvatarManager();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("avatar-modal").classList.contains("hidden")) closeAvatarManager();
  });
  $("retry").addEventListener("click", load);
  if (tg) {
    tg.setHeaderColor("#11100f");
    tg.setBackgroundColor("#11100f");
    tg.disableVerticalSwipes && tg.disableVerticalSwipes();
  }
  configureWinterEvent();
  load();
})();
