# Время света

![Время света](brand/logo.png)

**Время света** — кастомная интеграция Home Assistant для управления устройствами по времени из двух `timestamp`-сенсоров:
- время включения;
- время выключения.

## Возможности
- настройка через UI
- отдельные блоки ВКЛ и ВЫКЛ
- действия `turn_on`, `turn_off`, `toggle`
- выбор нескольких устройств
- сдвиг времени в минутах
- догонка пропущенных событий
- диагностические сенсоры
- встроенные иконка и логотип

## Установка через HACS
1. Открой **HACS** → **⋮** → **Custom repositories**
2. Добавь репозиторий: `https://github.com/bezuglyy/time_of_light`
3. Выбери категорию **Integration**
4. Установи **Время света**
5. Перезапусти Home Assistant

## Что есть в архиве
- `custom_components/time_of_light/`
- `brand/icon.png`
- `brand/logo.png`
- `custom_components/time_of_light/icon.png`
- `custom_components/time_of_light/logo.png`
- `README.md`
- `CHANGELOG.md`
- `hacs.json`
- `info.md`
- `LICENSE`
- `install.sh`

## Что улучшено
- встроены новые `icon.png` и `logo.png`
- русское название интеграции
- дополнены переводы и описания
- обновлён `manifest.json`
- добавлен `integration_type`
- улучшена совместимость через `entry.runtime_data`

## Лицензия
MIT
