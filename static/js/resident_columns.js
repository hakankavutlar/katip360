(() => {
  'use strict';
  const list = document.getElementById('column-list');
  const form = document.getElementById('column-form');
  if (!list || !form) return;
  const items = () => Array.from(list.querySelectorAll('.column-item'));
  const checks = () => Array.from(list.querySelectorAll('input[type="checkbox"]'));
  const announce = document.getElementById('column-announcement');
  let dragged = null;
  document.getElementById('column-tools').hidden = false;
  list.classList.add('is-interactive');
  function refresh() {
    const rows = items();
    rows.forEach((row, i) => {
      row.querySelector('.column-up').disabled = i === 0;
      row.querySelector('.column-down').disabled = i === rows.length - 1;
    });
    const all = checks();
    document.getElementById('column-count').textContent = `${all.filter(c => c.checked).length} / ${all.length} seçili`;
  }
  function report(row) {
    refresh();
    announce.textContent = `${row.querySelector('label span').textContent}: ${items().indexOf(row) + 1}. sıra`;
  }
  list.addEventListener('click', e => {
    const button = e.target.closest('.column-up, .column-down');
    if (!button) return;
    const row = button.closest('.column-item');
    if (button.classList.contains('column-up') && row.previousElementSibling) {
      list.insertBefore(row, row.previousElementSibling);
    } else if (button.classList.contains('column-down') && row.nextElementSibling) {
      list.insertBefore(row.nextElementSibling, row);
    }
    report(row);
    // DOM taşımasından sonra klavye odağını koru.
    (button.disabled ? row.querySelector(button.classList.contains('column-up') ? '.column-down' : '.column-up') : button).focus();
  });
  list.addEventListener('dragstart', e => {
    const handle = e.target.closest('.column-handle');
    if (!handle) { e.preventDefault(); return; }
    dragged = handle.closest('.column-item');
    dragged.classList.add('dragging');
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', dragged.dataset.key);
  });
  list.addEventListener('dragover', e => {
    if (!dragged) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    const target = e.target.closest('.column-item');
    if (!target || target === dragged) return;
    const rect = target.getBoundingClientRect();
    list.insertBefore(dragged, e.clientY < rect.top + rect.height / 2 ? target : target.nextElementSibling);
  });
  function finishDrag() {
    if (!dragged) return;
    dragged.classList.remove('dragging');
    report(dragged);
    dragged = null;
  }
  list.addEventListener('drop', e => { if (dragged) { e.preventDefault(); finishDrag(); } });
  list.addEventListener('dragend', finishDrag);
  list.addEventListener('change', refresh);
  document.getElementById('select-all-columns').addEventListener('click', () => { checks().forEach(c => c.checked = true); refresh(); });
  document.getElementById('clear-columns').addEventListener('click', () => { checks().forEach(c => c.checked = false); refresh(); });
  form.addEventListener('submit', e => {
    if (e.submitter && e.submitter.value === 'reset') return;
    if (!checks().some(c => c.checked)) {
      e.preventDefault();
      announce.textContent = 'En az bir sütun seçmelisiniz.';
      checks()[0].focus();
    }
  });
  refresh();
})();
