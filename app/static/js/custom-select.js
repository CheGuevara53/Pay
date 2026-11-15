(function() {
  'use strict';

  // Внедряем стили прямо из JS, чтобы они не терялись при очистке CSS
  if (!document.getElementById('custom-select-styles')) {
    var style = document.createElement('style');
    style.id = 'custom-select-styles';
    style.innerHTML = `
      select.select-input[data-custom-initialized="true"] {
        display: none !important;
      }
      .custom-select {
        position: relative;
        display: inline-block;
        min-width: 160px;
        height: 42px;
      }
      .custom-select-trigger {
        display: flex;
        align-items: center;
        justify-content: space-between;
        width: 100%;
        height: 42px;
        background-color: var(--bg-0);
        border: 1px solid var(--border-strong);
        color: var(--text-0);
        border-radius: var(--radius-sm);
        padding: 0 12px;
        font-size: 13px;
        font-family: inherit;
        cursor: pointer;
        text-align: left;
        box-sizing: border-box;
      }
      .custom-select-trigger:hover {
        border-color: var(--green);
      }
      .custom-select-trigger .icon {
        width: 14px;
        height: 14px;
        color: var(--text-2);
        flex-shrink: 0;
        margin-left: 8px;
        transition: transform 0.2s;
      }
      .custom-select-options {
        display: none;
        position: absolute;
        top: calc(100% + 4px);
        left: 0;
        right: 0;
        background: var(--bg-2);
        border: 1px solid var(--border-strong);
        border-radius: var(--radius-sm);
        box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
        z-index: 1000;
        overflow: hidden;
        max-height: 240px;
        overflow-y: auto;
      }
      .custom-select-options.show {
        display: block;
      }
      .custom-select-option {
        padding: 10px 14px 10px 30px;
        font-size: 13px;
        color: var(--text-0);
        cursor: pointer;
        transition: background 0.12s;
        position: relative;
      }
      .custom-select-option:hover {
        background: var(--bg-3);
      }
      .custom-select-option.selected {
        color: var(--green-soft);
        font-weight: 600;
      }
      .custom-select-option.selected::before {
        content: '✓';
        position: absolute;
        left: 10px;
        top: 50%;
        transform: translateY(-50%);
        color: var(--green);
        font-weight: bold;
        font-size: 14px;
      }
    `;
    document.head.appendChild(style);
  }

  window.initCustomSelects = function() {
    document.querySelectorAll('select.select-input:not([data-custom-initialized])').forEach(function(select) {
      select.setAttribute('data-custom-initialized', 'true');

      var wrapper = document.createElement('div');
      wrapper.className = 'custom-select';

      var trigger = document.createElement('button');
      trigger.type = 'button';
      trigger.className = 'custom-select-trigger';
      trigger.innerHTML = '<span class="custom-select-value"></span>' + 
        '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>';

      var optionsContainer = document.createElement('div');
      optionsContainer.className = 'custom-select-options';

      function updateTriggerText() {
        var selectedOption = select.options[select.selectedIndex];
        var text = selectedOption ? selectedOption.textContent : '';
        trigger.querySelector('.custom-select-value').textContent = text;
      }

      function renderOptions() {
        optionsContainer.innerHTML = '';
        Array.from(select.options).forEach(function(opt) {
          var optionEl = document.createElement('div');
          optionEl.className = 'custom-select-option';
          if (opt.value === select.value) {
            optionEl.classList.add('selected');
          }
          optionEl.textContent = opt.textContent;
          optionEl.dataset.value = opt.value;
          
          optionEl.addEventListener('click', function(e) {
            e.stopPropagation();
            select.value = opt.value;
            select.dispatchEvent(new Event('change', { bubbles: true }));
            updateTriggerText();
            optionsContainer.classList.remove('show');
            optionsContainer.querySelectorAll('.custom-select-option').forEach(function(o) { o.classList.remove('selected'); });
            optionEl.classList.add('selected');
          });
          optionsContainer.appendChild(optionEl);
        });
      }

      trigger.addEventListener('click', function(e) {
        e.stopPropagation();
        document.querySelectorAll('.custom-select-options.show').forEach(function(container) {
          if (container !== optionsContainer) container.classList.remove('show');
        });
        optionsContainer.classList.toggle('show');
      });

      select.parentNode.insertBefore(wrapper, select);
      wrapper.appendChild(select);
      wrapper.appendChild(trigger);
      wrapper.appendChild(optionsContainer);

      select.style.display = 'none';

      updateTriggerText();
      renderOptions();

      document.addEventListener('click', function(e) {
        if (!wrapper.contains(e.target)) {
          optionsContainer.classList.remove('show');
        }
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', window.initCustomSelects);
  } else {
    window.initCustomSelects();
  }

  document.addEventListener('htmx:afterSwap', window.initCustomSelects);
  document.addEventListener('htmx:load', window.initCustomSelects);
})();
