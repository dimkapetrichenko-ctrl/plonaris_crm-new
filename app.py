{% extends 'base.html' %}
{% block content %}

<!-- СТИЛІ ТА СКРИПТ РЕДАКТОРА QUILL -->
<link href="https://cdn.jsdelivr.net/npm/quill@2.0.2/dist/quill.snow.css" rel="stylesheet" />

{% with messages = get_flashed_messages(with_categories=true) %}
  {% if messages %}
    {% for category, message in messages %}
      <div class="alert alert-{{ category }} alert-dismissible fade show py-2 px-3 mb-2 shadow-sm" role="alert">
        {{ message }}
        <button type="button" class="btn-close py-2" data-bs-dismiss="alert" aria-label="Close"></button>
      </div>
    {% endfor %}
  {% endif %}
{% endwith %}

<div class="row mb-3">
    <div class="col-md-12 d-flex justify-content-between align-items-center flex-wrap gap-2">
        <div class="d-flex align-items-center gap-2">
            <a href="{{ url_for('index') }}" class="btn btn-sm btn-secondary">◀ Назад до списку</a>
            <span class="badge bg-success-subtle text-success border border-success px-3 py-1.5 font-monospace fw-bold" style="font-size: 0.85rem;">
                🏆 Оплат: <strong>{{ deal_count or 0 }}</strong> | Сума: <strong>{{ "{:,.2f}".format(deal_total_sum or 0) }} zł</strong>
            </span>
        </div>
        
        <div class="d-flex gap-2">
            <!-- КНОПКА ЗЧИТУВАННЯ PDF САМЕ ДЛЯ ЦЬОГО КЛІЄНТА -->
            <button type="button" class="btn btn-outline-success btn-sm fw-bold shadow-sm d-flex align-items-center gap-1" onclick="document.getElementById('clientInvoiceFileInput').click()">
                <i class="bi bi-file-earmark-pdf"></i> Зчитати рахунок (PDF)
            </button>
            <input type="file" id="clientInvoiceFileInput" accept=".pdf" style="display: none;" onchange="uploadClientInvoiceFile(this, {{ client.id }})">

            {% if client.is_active %}
            <button class="btn btn-sm btn-outline-danger fw-bold shadow-sm" type="button" data-bs-toggle="modal" data-bs-target="#deactivateModal">
                ⛔ В архів
            </button>
            {% else %}
            <form action="{{ url_for('toggle_client_status', client_id=client.id) }}" method="POST" class="m-0" onsubmit="return confirm('Відновити партнера в активну базу?');">
                <input type="hidden" name="action" value="activate">
                <button type="submit" class="btn btn-sm btn-success fw-bold shadow-sm">
                    🟢 Активувати з архіву
                </button>
            </form>
            {% endif %}

            {% if client.email or client.email_2 %}
            <button class="btn btn-brand btn-sm fw-bold shadow-sm" type="button" data-bs-toggle="collapse" data-bs-target="#emailFormCollapse" aria-expanded="false" aria-controls="emailFormCollapse">
                ✉️ Надіслати Email
            </button>
            {% else %}
            <button class="btn btn-secondary btn-sm fw-bold shadow-sm" disabled title="Не заповнено Email">
                ✉️ Надіслати Email (Немає адреси)
            </button>
            {% endif %}
        </div>
    </div>
</div>

{% if not client.is_active %}
<div class="alert alert-danger shadow-sm py-2 px-3 mb-3 d-flex justify-content-between align-items-center">
    <div>
        <strong>⛔ ЦЕЙ КОНТАКТ В АРХІВІ.</strong>
        <br><small><strong>Причина:</strong> {{ client.deactivation_reason or 'Не вказана' }}</small>
    </div>
</div>
{% endif %}

<div class="collapse my-3" id="emailFormCollapse">
    <div class="card card-body bg-dark text-white border-secondary shadow-sm">
        <div class="d-flex justify-content-between align-items-center mb-3 flex-wrap gap-2">
            <h5 class="card-title text-success mb-0">📬 Нове повідомлення для: {{ client.name }}</h5>
            <span class="badge bg-success-subtle text-success border border-success">Від: {{ mail_username or 'biuro@plonaris.com' }}</span>
        </div>
        <form action="/send_client_email" method="POST" enctype="multipart/form-data" id="crmEmailForm">
            <input type="hidden" name="client_id" value="{{ client.id }}">
            
            <div class="mb-2">
                <label for="email" class="form-label mb-0.5 small text-muted">Email одержувача:</label>
                <input type="email" class="form-control form-control-sm bg-light text-dark fw-semibold" id="email" name="email" list="client_emails_list" value="{{ client.email or client.email_2 }}" required>
                <datalist id="client_emails_list">
                    {% if client.email %}<option value="{{ client.email }}">{% endif %}
                    {% if client.email_2 %}<option value="{{ client.email_2 }}">{% endif %}
                </datalist>
            </div>
            
            <div class="mb-2">
                <label for="subject" class="form-label mb-0.5 small text-muted">Тема листа:</label>
                <input type="text" class="form-control form-control-sm bg-light text-dark fw-bold" id="subject" name="subject" placeholder="Введіть тему листа..." required>
            </div>

            <div class="mb-2">
                <label for="attachments" class="form-label mb-0.5 small text-muted">📎 Вкладення (PDF, Excel, каталог — необов'язково):</label>
                <input type="file" class="form-control form-control-sm bg-light text-dark" id="attachments" name="attachments" multiple>
            </div>

            <div class="mb-3 text-dark bg-light rounded">
                <label class="form-label mb-0.5 small text-white bg-dark w-100 p-1 rounded-top m-0">Текст повідомлення:</label>
                <input type="hidden" name="body" id="emailBodyHidden">
                
                <div id="editor-container" style="min-height: 200px; font-size: 15px; background-color: #ffffff; cursor: text;">
                    <p>Dzień dobry / Доброго дня!</p>
                </div>
            </div>
            
            <div class="d-flex justify-content-end gap-2">
                <button class="btn btn-sm btn-outline-secondary text-white" type="button" data-bs-toggle="collapse" data-bs-target="#emailFormCollapse">Скасувати</button>
                <button type="submit" id="btnSendClientEmail" class="btn btn-sm btn-success fw-bold px-4 shadow-sm">🚀 Відправити лист</button>
            </div>
        </form>
    </div>
</div>

<div class="row">
    <!-- ЛІВА КОЛОНКА -->
    <div class="col-md-5 mb-4">
        <div class="card shadow-sm" style="position: sticky; top: 15px; max-height: calc(100vh - 90px); display: flex; flex-direction: column;">
            <div class="card-header bg-success text-white py-2" style="flex-shrink: 0;">
                <h5 class="mb-0 fs-6">⚙️ Картка партнера: {{ client.name }}</h5>
            </div>
            
            <div class="card-body p-3" style="font-size: 0.9rem; overflow-y: auto; flex-grow: 1;">
                <form action="{{ url_for('edit_client', client_id=client.id) }}" method="POST">
                    <div class="mb-2">
                        <label class="form-label mb-1"><b>Назва компанії *</b></label>
                        <input type="text" name="name" class="form-control form-control-sm fw-bold" value="{{ client.name }}" required>
                    </div>

                    <div class="mb-2">
                        <label class="form-label mb-1"><b>NIP / TAX Number</b></label>
                        <input type="text" name="nip" class="form-control form-control-sm font-monospace text-success fw-bold" value="{{ client.nip or '' }}" placeholder="напр. PL1234567890">
                    </div>

                    <div class="mb-2">
                        <label class="form-label mb-1">Тип контрагента</label>
                        <select name="buyer_type" class="form-select form-select-sm fw-bold">
                            <option value="постачальник" {% if client.buyer_type == 'постачальник' %}selected{% endif %}>постачальник</option>
                            <option value="інтернет-магазин" {% if client.buyer_type == 'інтернет-магазин' %}selected{% endif %}>інтернет-магазин</option>
                            <option value="гуртовий клієнт" {% if client.buyer_type == 'гуртовий клієнт' %}selected{% endif %}>гуртовий клієнт</option>
                            <option value="фермерське господарство" {% if client.buyer_type == 'фермерське господарство' %}selected{% endif %}>фермерське господарство</option>
                            <option value="виробник" {% if client.buyer_type == 'виробник' %}selected{% endif %}>виробник</option>
                            <option value="надання послуг" {% if client.buyer_type == 'надання послуг' %}selected{% endif %}>надання послуг</option>
                            <option value="роздрібний покупець" {% if client.buyer_type == 'роздрібний покупець' %}selected{% endif %}>роздрібний покупець</option>
                            <option value="дилер сг техніки" {% if client.buyer_type == 'дилер сг техніки' %}selected{% endif %}>дилер сг техніки</option>
                            <option value="не вказано" {% if client.buyer_type == 'не вказано' or not client.buyer_type %}selected{% endif %}>не вказано</option>
                        </select>
                    </div>
                    
                    <div class="mb-2">
                        <label class="form-label mb-1"><b>Статус / Зацікавленість *</b></label>
                        <select name="interest_level" id="client_interest_level" class="form-select form-select-sm fw-semibold" onchange="toggleDealStageVisibility()" required>
                            <option value="не опрацьовано" {% if client.interest_level == 'не опрацьовано' %}selected{% endif %}>Прозорий — не опрацьовано</option>
                            <option value="немає зацікавленості" {% if client.interest_level == 'немає зацікавленості' %}selected{% endif %}>Немає зацікавленості</option>
                            <option value="середня зацікавленість" {% if client.interest_level == 'середня зацікавленість' %}selected{% endif %}>🟡 Середня зацікавленість</option>
                            <option value="зацікавленість" {% if client.interest_level == 'зацікавленість' %}selected{% endif %}>🟢 Зелений — висока</option>
                        </select>
                    </div>

                    <div id="deal_stage_container" class="mb-2 p-2 bg-success-subtle border border-success rounded-3" style="display: none;">
                        <label class="form-label mb-1 fw-bold text-success-emphasis small">🎯 Етап угоди:</label>
                        <select name="deal_stage" id="client_deal_stage" class="form-select form-select-sm fw-bold">
                            <option value="none" {% if client.deal_stage == 'none' or not client.deal_stage %}selected{% endif %}>⚪ Немає активної угоди</option>
                            <option value="request" {% if client.deal_stage == 'request' %}selected{% endif %}>📩 1. Запит / Підбір</option>
                            <option value="offer_sent" {% if client.deal_stage == 'offer_sent' %}selected{% endif %}>📄 2. Рахунок / КП</option>
                            <option value="paid_shipped" {% if client.deal_stage == 'paid_shipped' %}selected{% endif %}>📦 3. Оплачено / Відвантажено</option>
                            <option value="regular" {% if client.deal_stage == 'regular' %}selected{% endif %}>🤝 4. Постійний партнер</option>
                        </select>
                    </div>

                    <div class="mb-2">
                        <label class="form-label mb-1">Веб-сайт</label>
                        <input type="text" name="website" id="client_website_input" class="form-control form-control-sm" value="{{ client.website or '' }}" placeholder="www.example.com">
                    </div>
                    <div class="mb-2">
                        <label class="form-label mb-1">Країна</label>
                        <input type="text" name="country" class="form-control form-control-sm" value="{{ client.country }}">
                    </div>
                    <div class="mb-2">
                        <label class="form-label mb-1">Адреса</label>
                        <input type="text" name="address" class="form-control form-control-sm" value="{{ client.address }}">
                    </div>

                    <h6 class="text-success mt-3 border-bottom pb-1 mb-1">👤 Контактна особа №1</h6>
                    <div class="mb-1"><input type="text" name="contact_person" class="form-control form-control-sm" value="{{ client.contact_person }}" placeholder="Ім'я / ПІБ"></div>
                    <div class="mb-1"><input type="text" name="position" class="form-control form-control-sm" value="{{ client.position }}" placeholder="Посада"></div>
                    <div class="mb-1"><input type="text" name="phone" class="form-control form-control-sm" value="{{ client.phone }}" placeholder="Телефон"></div>
                    <div class="mb-1"><input type="text" name="whatsapp_1" class="form-control form-control-sm border-success text-success fw-bold" value="{{ client.whatsapp_1 or '' }}" placeholder="🟢 WhatsApp №1"></div>
                    <div class="mb-2"><input type="email" name="email" class="form-control form-control-sm" value="{{ client.email }}" placeholder="Email"></div>

                    <h6 class="text-success mt-3 border-bottom pb-1 mb-1">👤 Контактна особа №2</h6>
                    <div class="mb-1"><input type="text" name="contact_person_2" class="form-control form-control-sm" value="{{ client.contact_person_2 }}" placeholder="Ім'я / ПІБ"></div>
                    <div class="mb-1"><input type="text" name="position_2" class="form-control form-control-sm" value="{{ client.position_2 }}" placeholder="Посада"></div>
                    <div class="mb-1"><input type="text" name="phone_2" class="form-control form-control-sm" value="{{ client.phone_2 }}" placeholder="Телефон / Додатковий"></div>
                    <div class="mb-1"><input type="text" name="whatsapp_2" class="form-control form-control-sm border-success text-success fw-bold" value="{{ client.whatsapp_2 or '' }}" placeholder="🟢 WhatsApp №2"></div>
                    <div class="mb-2"><input type="email" name="email_2" class="form-control form-control-sm" value="{{ client.email_2 }}" placeholder="Email"></div>

                    <h6 class="text-success mt-3 border-bottom pb-1 mb-1 d-flex justify-content-between align-items-center">
                        <span>📅 Планування дії</span>
                        <button type="button" class="btn btn-xs btn-outline-success py-0 px-1" data-bs-toggle="modal" data-bs-target="#workloadModal" onclick="renderWorkloadCalendar()">
                            📊 Календар навантаження
                        </button>
                    </h6>
                    <div class="row g-2">
                        <div class="col-6">
                            <input type="date" name="next_event_date" id="next_event_date_input" class="form-control form-control-sm fw-bold" value="{{ client.next_event_date }}" onchange="checkWorkload(this.value)">
                        </div>
                        <div class="col-6">
                            <select name="next_event_type" id="next_event_type_select" class="form-select form-select-sm">
                                <option value="" {% if not client.next_event_type %}selected{% endif %}>-- Оберіть дію --</option>
                                <option value="call" {% if client.next_event_type == 'call' %}selected{% endif %}>📞 Дзвінок</option>
                                <option value="visit" {% if client.next_event_type == 'visit' %}selected{% endif %}>🚗 Візит</option>
                                <option value="email" {% if client.next_event_type == 'email' %}selected{% endif %}>✉️ Лист</option>
                            </select>
                        </div>
                    </div>
                    <div id="workload_badge_box" class="mt-1" style="font-size: 0.78rem;"></div>

                    <div class="mt-3">
                        <button type="submit" class="btn btn-sm btn-brand w-100 fw-bold">💾 Зберегти зміни</button>
                    </div>
                </form>

                <form action="{{ url_for('delete_client', client_id=client.id) }}" method="POST" class="mt-2" onsubmit="return confirm('Видалити цей запис із бази?');">
                    <button type="submit" class="btn btn-sm btn-outline-danger w-100 fw-bold" style="font-size: 0.8rem;">❌ Видалити з бази</button>
                </form>
            </div>
        </div>
    </div>

    <!-- ПРАВА КОЛОНКА -->
    <div class="col-md-7">
        <div id="quick_sale_card" class="card shadow-sm mb-3 border-success" style="display: none;">
            <div class="card-header bg-success text-white py-1.5 fw-bold d-flex justify-content-between align-items-center">
                <span>💰 Фіксація продажу / оплати</span>
                <span class="badge bg-white text-success font-monospace">+ В річний план</span>
            </div>
            <div class="card-body p-2.5 bg-light-subtle" style="font-size: 0.85rem;">
                <form action="/add_quick_sale/{{ client.id }}" method="POST">
                    <div class="row g-2">
                        <div class="col-md-3">
                            <label class="form-label mb-0 small text-muted">Сума, PLN (zł) *</label>
                            <input type="number" step="0.01" name="amount" class="form-control form-control-sm fw-bold text-success" placeholder="0.00 zł" required>
                        </div>
                        <div class="col-md-3">
                            <label class="form-label mb-0 small text-muted">№ Рахунку / ТТН</label>
                            <input type="text" name="invoice_no" class="form-control form-control-sm" placeholder="FV-2026/...">
                        </div>
                        <div class="col-md-3">
                            <label class="form-label mb-0 small text-muted">Дата оплати</label>
                            <input type="date" name="payment_date" class="form-control form-control-sm">
                        </div>
                        <div class="col-md-3">
                            <label class="form-label mb-0 small text-muted">Контроль отримання</label>
                            <select name="next_action_days" class="form-select form-select-sm">
                                <option value="5">через 5 днів</option>
                                <option value="7" selected>через 7 днів</option>
                                <option value="10">через 10 днів</option>
                                <option value="14">через 14 днів</option>
                            </select>
                        </div>
                    </div>
                    <button type="submit" class="btn btn-sm btn-success fw-bold w-100 mt-2 shadow-xs">
                        🚀 Зафіксувати оплату в PLN
                    </button>
                </form>
            </div>
        </div>

        <div class="card shadow-sm mb-3 border-success">
            <div class="card-header bg-success text-white py-1.5 fw-bold d-flex justify-content-between align-items-center">
                <span>📦 Зафіксувати відсутній товар (упущений попит)</span>
            </div>
            <div class="card-body p-2 bg-light" style="font-size: 0.85rem;">
                <form action="/add_lost_demand" method="POST">
                    <input type="hidden" name="client_id" value="{{ client.id }}">
                    <div class="row g-2">
                        <div class="col-md-4">
                            <input type="text" name="article" class="form-control form-control-sm fw-bold text-success" placeholder="Артикул / Назва *" required>
                        </div>
                        <div class="col-md-5">
                            <input type="text" name="title" class="form-control form-control-sm" placeholder="Опис / Категорія">
                        </div>
                        <div class="col-md-3">
                            <input type="number" name="quantity" class="form-control form-control-sm fw-bold" value="1" min="1" placeholder="К-сть">
                        </div>
                        <div class="col-md-4">
                            <select name="status" class="form-select form-select-sm fw-bold">
                                <option value="lost" selected>🔴 Немає (Відмова)</option>
                                <option value="waiting">🟡 Чекає поставки</option>
                                <option value="replaced">🟢 Запропоновано аналог</option>
                            </select>
                        </div>
                        <div class="col-md-8">
                            <input type="text" name="note" class="form-control form-control-sm" placeholder="Коментар...">
                        </div>
                    </div>
                    <button type="submit" class="btn btn-sm btn-success fw-bold w-100 mt-2">💾 Записати дефіцит</button>
                </form>

                {% if client_lost_demand %}
                <div class="mt-2 border-top pt-2">
                    <div class="fw-bold text-muted mb-1" style="font-size:0.78rem;">Зафіксовані дефіцитні позиції:</div>
                    <ul class="list-group list-group-flush" style="font-size:0.8rem;">
                        {% for item in client_lost_demand %}
                        <li class="list-group-item d-flex justify-content-between align-items-center p-1">
                            <div>
                                <strong class="text-success">{{ item.article }}</strong> — {{ item.title or '' }} ({{ item.quantity }} шт.)
                                <br><span class="text-muted small">{{ item.note or '' }}</span>
                            </div>
                            <form action="/delete_lost_demand/{{ item.id }}" method="POST" onsubmit="return confirm('Видалити?');">
                                <input type="hidden" name="client_id" value="{{ client.id }}">
                                <button type="submit" class="btn btn-xs btn-outline-danger py-0 px-1">🗑️</button>
                            </form>
                        </li>
                        {% endfor %}
                    </ul>
                </div>
                {% endif %}
            </div>
        </div>

        <div class="card shadow-sm mb-3">
            <div class="card-header bg-dark text-white py-2">
                <h5 class="mb-0 fs-6">✍️ Додати результат контакту</h5>
            </div>
            <div class="card-body p-3">
                <form method="POST">
                    <div class="mb-2 d-flex gap-3" style="font-size: 0.85rem;">
                        <span class="fw-bold text-muted">Хто пише:</span>
                        <div class="form-check">
                            <input class="form-check-input" type="radio" name="author" value="Продажі" id="role_sales" checked onclick="localStorage.setItem('crm_role', 'Продажі')">
                            <label class="form-check-label fw-bold text-success" for="role_sales">💼 Продажі</label>
                        </div>
                        <div class="form-check">
                            <input class="form-check-input" type
