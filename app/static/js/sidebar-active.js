// Управление активным пунктом меню и закрытие мобильного меню
function updateSidebarActive() {
  const path = window.location.pathname;
  const links = document.querySelectorAll('.sidebar nav a:not(.disabled)');

  links.forEach(link => {
    const href = link.getAttribute('href');
    if (!href || href === '#') return;

    link.classList.remove('active');

    if (href === path) {
      link.classList.add('active');
    } else if (href !== '/admin' && href !== '/merchant' && href !== '/trader' && path.startsWith(href)) {
      link.classList.add('active');
    }
  });
}

// Запуск при первой загрузке
document.addEventListener('DOMContentLoaded', updateSidebarActive);

// Перехватываем событие HTMX после подгрузки контента
document.body.addEventListener('htmx:afterSwap', updateSidebarActive);
document.body.addEventListener('htmx:pushedIntoHistory', updateSidebarActive);

// На случай перехода "Назад" в браузере
window.addEventListener('popstate', updateSidebarActive);

// ЗАКРЫТИЕ МЕНЮ ПРИ КЛИКЕ НА ССЫЛКУ (на телефоне)
document.addEventListener('click', function(e) {
  const link = e.target.closest('.sidebar a');
  if (link && window.innerWidth < 1024) {
    document.body.classList.remove('sidebar-open');
  }
});

// Дополнительная страховка: если HTMX начал запрос из меню — закрываем
document.addEventListener('htmx:beforeRequest', function(evt) {
  if (evt.target.closest('.sidebar')) {
    document.body.classList.remove('sidebar-open');
  }
});
