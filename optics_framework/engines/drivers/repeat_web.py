"""Read-only DOM snapshot shared by browser repeat observations."""

REPEAT_SOURCE = """() => {
    if (!document.documentElement) return null;
    const snapshot = document.documentElement.cloneNode(true);
    const live = document.querySelectorAll('input, textarea, option');
    snapshot.querySelectorAll('input, textarea, option').forEach((copy, index) => {
        const control = live[index];
        if (!control) return;
        if (control.tagName === 'OPTION') {
            copy.toggleAttribute('selected', control.selected);
        } else if (control.tagName === 'TEXTAREA') {
            copy.textContent = control.value;
        } else if (control.type === 'checkbox' || control.type === 'radio') {
            copy.toggleAttribute('checked', control.checked);
        } else if (control.type === 'password' || control.type === 'file') {
            copy.removeAttribute('value');
        } else {
            copy.setAttribute('value', control.value);
        }
    });
    return snapshot.outerHTML;
}"""

# WebDriver expects a function body rather than an expression.
WEBDRIVER_REPEAT_SOURCE = "return (" + REPEAT_SOURCE + ")();"
