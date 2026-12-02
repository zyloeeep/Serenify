const buttons = document.querySelectorAll('.mood-btn');

function clearSelection(btn) {
btn.dataset.selected = '';
btn.setAttribute('aria-pressed', 'false');
btn.style.backgroundColor = '';
btn.querySelector('.mood-label').style.color = '';
}

buttons.forEach(btn => {
btn.addEventListener('click', () => {
    const wasSelected = btn.dataset.selected === 'true';

    buttons.forEach(clearSelection);

    if (wasSelected) return;

    // The selected look (ring + gentle bounce on the mascot) is in CSS (.sx-mood).
    const color = btn.style.getPropertyValue('--c').trim();
    btn.dataset.selected = 'true';
    btn.setAttribute('aria-pressed', 'true');
    btn.style.backgroundColor = color + '22';
    btn.querySelector('.mood-label').style.color = color;
});
});
