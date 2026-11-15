// Надёжное выпадающее меню
window.toggleDropdown = function(btn, event, id) {
  if (event) {
    event.stopPropagation();
    event.preventDefault();
  }

  const menu = document.getElementById('dropdown-' + id);
  if (!menu) return;

  // Закрываем все другие меню
  document.querySelectorAll('.dropdown-menu.show').forEach(m => {
    if (m.id !== 'dropdown-' + id) resetMenu(m);
  });

  // Если текущее открыто — закрываем
  if (menu.classList.contains('show')) {
    resetMenu(menu);
    return;
  }

  // Открываем
  menu.classList.add('show');

  // Измеряем размеры (позиция: fixed из CSS)
  const mr = menu.getBoundingClientRect();
  const rect = btn.getBoundingClientRect();

  let top = rect.bottom + 6;
  let left = rect.right - mr.width;

  if (left < 10) left = 10;
  if (top + mr.height > window.innerHeight - 10) {
    top = rect.top - mr.height - 6;
  }
  if (top < 10) top = 10;

  // Позиционируем напрямую
  menu.style.top = top + 'px';
  menu.style.left = left + 'px';
};

function resetMenu(menu) {
  menu.classList.remove('show');
  menu.style.top = '';
  menu.style.left = '';
}

// Закрытие при клике вне меню
document.addEventListener('click', function(e) {
  if (!e.target.closest('.dropdown') && !e.target.closest('.dropdown-menu')) {
    document.querySelectorAll('.dropdown-menu.show').forEach(resetMenu);
  }
});

// Закрытие при скролле
window.addEventListener('scroll', function() {
  document.querySelectorAll('.dropdown-menu.show').forEach(resetMenu);
}, true);

// Закрытие при ресайзе
window.addEventListener('resize', function() {
  document.querySelectorAll('.dropdown-menu.show').forEach(resetMenu);
});
