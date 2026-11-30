/**
 * An accessible text combobox with a popup listbox (WAI-ARIA 1.2 pattern).
 * Options are supplied by the caller on every render, so the same widget
 * serves the synchronous activity list and the async destination search.
 */
let sequence = 0;
export function createCombobox(config) {
    sequence += 1;
    const listId = `${config.id}-listbox-${sequence}`;
    const field = document.createElement("div");
    field.className = "field combobox";
    const label = document.createElement("label");
    label.className = "field__label";
    label.htmlFor = config.id;
    label.textContent = config.label;
    const wrap = document.createElement("div");
    wrap.className = "combobox__control";
    const input = document.createElement("input");
    input.id = config.id;
    input.className = "input combobox__input";
    input.type = "text";
    input.placeholder = config.placeholder;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", listId);
    const list = document.createElement("ul");
    list.id = listId;
    list.className = "combobox__list";
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", config.label);
    list.hidden = true;
    wrap.append(input, list);
    const error = document.createElement("p");
    error.className = "field__error";
    error.id = `${config.id}-error`;
    error.hidden = true;
    field.append(label, wrap);
    if (config.hint !== undefined) {
        const hint = document.createElement("p");
        hint.className = "field__hint";
        hint.id = `${config.id}-hint`;
        hint.textContent = config.hint;
        input.setAttribute("aria-describedby", hint.id);
        field.append(hint);
    }
    field.append(error);
    let current = [];
    let active = -1;
    let isOpen = false;
    let quietFocus = false;
    function optionId(index) {
        return `${listId}-option-${index}`;
    }
    function setActive(index) {
        active = index;
        const rows = list.querySelectorAll("[role=option]");
        rows.forEach((row, rowIndex) => {
            row.setAttribute("aria-selected", String(rowIndex === index));
            row.classList.toggle("combobox__option--active", rowIndex === index);
        });
        if (index >= 0) {
            input.setAttribute("aria-activedescendant", optionId(index));
            rows[index]?.scrollIntoView({ block: "nearest" });
        }
        else {
            input.removeAttribute("aria-activedescendant");
        }
    }
    function render() {
        const query = input.value;
        current = config.options(query);
        const message = config.message(query, current.length);
        list.textContent = "";
        let lastGroup;
        current.forEach((option, index) => {
            if (option.group !== undefined && option.group !== lastGroup) {
                lastGroup = option.group;
                const heading = document.createElement("li");
                heading.className = "combobox__group";
                heading.setAttribute("role", "presentation");
                heading.textContent = option.group;
                list.appendChild(heading);
            }
            const row = document.createElement("li");
            row.id = optionId(index);
            row.className = "combobox__option";
            row.setAttribute("role", "option");
            row.setAttribute("aria-selected", "false");
            const text = document.createElement("span");
            text.className = "combobox__text";
            const name = document.createElement("span");
            name.className = "combobox__label";
            name.textContent = option.label;
            text.append(name);
            if (option.detail) {
                const detail = document.createElement("span");
                detail.className = "combobox__detail";
                detail.textContent = option.detail;
                text.append(detail);
            }
            row.append(text);
            if (option.badge) {
                const badge = document.createElement("span");
                badge.className = "combobox__badge";
                badge.textContent = option.badge;
                row.append(badge);
            }
            // Keep focus in the input so the list does not close before the click.
            row.addEventListener("mousedown", (event) => event.preventDefault());
            row.addEventListener("click", () => choose(index));
            list.appendChild(row);
        });
        if (message !== null) {
            const row = document.createElement("li");
            row.className = "combobox__message";
            row.setAttribute("role", "presentation");
            row.textContent = message;
            list.appendChild(row);
        }
        const shouldShow = isOpen && (current.length > 0 || message !== null);
        list.hidden = !shouldShow;
        input.setAttribute("aria-expanded", String(shouldShow));
        const selected = config.selectedId?.() ?? null;
        const selectedIndex = selected === null ? -1 : current.findIndex((option) => option.id === selected);
        setActive(selectedIndex >= 0 ? selectedIndex : current.length > 0 && query.trim() !== "" ? 0 : -1);
    }
    function open() {
        isOpen = true;
        render();
    }
    function close() {
        isOpen = false;
        list.hidden = true;
        input.setAttribute("aria-expanded", "false");
        setActive(-1);
    }
    function choose(index) {
        const option = current[index];
        if (option === undefined)
            return;
        input.value = option.inputText ?? option.label;
        close();
        config.onSelect(option);
    }
    input.addEventListener("input", () => {
        setError(null);
        config.onInput?.(input.value);
        open();
    });
    input.addEventListener("focus", () => {
        if (quietFocus) {
            quietFocus = false;
            return;
        }
        if (config.openOnFocus === true || input.value.trim() !== "")
            open();
    });
    input.addEventListener("click", () => {
        if (!isOpen)
            open();
    });
    input.addEventListener("blur", () => close());
    input.addEventListener("keydown", (event) => {
        if (event.key === "ArrowDown") {
            event.preventDefault();
            if (!isOpen)
                open();
            if (current.length > 0)
                setActive((active + 1) % current.length);
        }
        else if (event.key === "ArrowUp") {
            event.preventDefault();
            if (!isOpen)
                open();
            if (current.length > 0)
                setActive(active <= 0 ? current.length - 1 : active - 1);
        }
        else if (event.key === "Enter") {
            if (isOpen && active >= 0) {
                event.preventDefault();
                choose(active);
            }
        }
        else if (event.key === "Escape") {
            if (isOpen) {
                event.preventDefault();
                event.stopPropagation();
                close();
            }
        }
    });
    function setError(message) {
        error.hidden = message === null;
        error.textContent = message ?? "";
        input.setAttribute("aria-invalid", String(message !== null));
        const described = [config.hint !== undefined ? `${config.id}-hint` : "", message !== null ? error.id : ""]
            .filter(Boolean)
            .join(" ");
        if (described)
            input.setAttribute("aria-describedby", described);
        else
            input.removeAttribute("aria-describedby");
    }
    return {
        field,
        input,
        refresh: () => {
            if (isOpen)
                render();
        },
        setText: (text) => {
            input.value = text;
        },
        close,
        setError,
        focusQuietly: () => {
            quietFocus = true;
            input.focus();
            quietFocus = false;
        },
    };
}
