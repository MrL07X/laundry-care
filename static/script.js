(function () {
    function rupiah(value) {
        const number = Number(value || 0);
        return new Intl.NumberFormat("id-ID", {
            style: "currency",
            currency: "IDR",
            maximumFractionDigits: 0
        }).format(number);
    }

    function setupRoleTabs() {
        document.querySelectorAll(".js-role-tabs").forEach(function (wrap) {
            const input = document.querySelector(".js-role-input");
            wrap.querySelectorAll(".role-tab").forEach(function (button) {
                button.addEventListener("click", function () {
                    wrap.querySelectorAll(".role-tab").forEach(function (item) {
                        item.classList.remove("active");
                    });
                    button.classList.add("active");
                    if (input) input.value = button.dataset.role;
                });
            });
        });
    }

    function setupPasswordToggle() {
        document.querySelectorAll(".js-password-toggle").forEach(function (button) {
            const shell = button.closest(".password-shell");
            const input = shell ? shell.querySelector(".js-password-input") : null;
            if (!input) return;

            button.addEventListener("click", function () {
                const visible = input.type === "text";
                input.type = visible ? "password" : "text";
                button.setAttribute("aria-pressed", String(!visible));
                button.setAttribute("aria-label", visible ? "Lihat password" : "Sembunyikan password");
                shell.classList.toggle("is-visible", !visible);
                input.focus();
            });
        });
    }

    function setupConfirmButtons() {
        document.querySelectorAll(".js-confirm").forEach(function (button) {
            button.addEventListener("click", function (event) {
                const message = button.dataset.message || "Lanjutkan tindakan ini?";
                if (!window.confirm(message)) {
                    event.preventDefault();
                }
            });
        });
    }

    function calculateTotal(form) {
        const service = form.querySelector(".js-service-select");
        const qty = form.querySelector(".js-qty-input");
        const preview = form.querySelector(".js-total-preview");
        if (!service || !qty || !preview) return;

        const selected = service.options[service.selectedIndex];
        const price = selected ? Number(selected.dataset.harga || 0) : 0;
        const amount = Number(qty.value || 0);
        preview.textContent = rupiah(price * amount);
    }

    function setupTransactionForms() {
        document.querySelectorAll(".js-transaction-form").forEach(function (form) {
            const service = form.querySelector(".js-service-select");
            const qty = form.querySelector(".js-qty-input");
            const customerMode = form.querySelector(".js-customer-mode");
            const newCustomer = form.querySelector(".js-new-customer");

            if (service) service.addEventListener("change", function () { calculateTotal(form); });
            if (qty) qty.addEventListener("input", function () { calculateTotal(form); });
            calculateTotal(form);

            if (customerMode && newCustomer) {
                customerMode.addEventListener("change", function () {
                    newCustomer.hidden = customerMode.value !== "__new__";
                    newCustomer.querySelectorAll("input, textarea").forEach(function (field) {
                        if (field.name === "nama_pelanggan_baru" || field.name === "no_hp_baru") {
                            field.required = customerMode.value === "__new__";
                        }
                    });
                });
            }
        });
    }

    function setupStatusButtons() {
        document.addEventListener("click", function (event) {
            const button = event.target.closest(".js-status-next");
            if (!button) return;

            button.disabled = true;
            const originalText = button.textContent;
            button.textContent = "Menyimpan...";

            fetch("/api/transaksi/" + button.dataset.id + "/status", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status: button.dataset.status })
            })
                .then(function (response) { return response.json().then(function (data) {
                    return { ok: response.ok, data: data };
                }); })
                .then(function (result) {
                    if (!result.ok || !result.data.ok) {
                        throw new Error(result.data.message || "Status gagal diperbarui.");
                    }
                    const row = button.closest("tr");
                    const pill = row ? row.querySelector(".status-pill") : null;
                    if (pill) pill.textContent = result.data.status;
                    if (result.data.next_status) {
                        button.dataset.status = result.data.next_status;
                        button.textContent = "Ke " + result.data.next_status;
                        button.disabled = false;
                    } else {
                        button.replaceWith(document.createTextNode("Selesai"));
                    }
                })
                .catch(function (error) {
                    alert(error.message);
                    button.textContent = originalText;
                    button.disabled = false;
                });
        });
    }

    function setupCharts() {
        document.querySelectorAll(".js-bar-chart").forEach(function (canvas) {
            let labels = [];
            let values = [];
            try {
                labels = JSON.parse(canvas.dataset.labels || "[]");
                values = JSON.parse(canvas.dataset.values || "[]").map(Number);
            } catch (error) {
                labels = [];
                values = [];
            }
            drawBarChart(canvas, labels, values);
            window.addEventListener("resize", function () {
                drawBarChart(canvas, labels, values);
            });
        });
    }

    function drawBarChart(canvas, labels, values) {
        const rect = canvas.getBoundingClientRect();
        const width = Math.max(rect.width, 320);
        const height = Math.max(rect.height, 240);
        const ratio = window.devicePixelRatio || 1;
        canvas.width = width * ratio;
        canvas.height = height * ratio;
        const ctx = canvas.getContext("2d");
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        ctx.clearRect(0, 0, width, height);

        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, width, height);

        if (!values.length) {
            ctx.fillStyle = "#697579";
            ctx.font = "14px sans-serif";
            ctx.fillText("Belum ada data untuk grafik.", 18, 32);
            return;
        }

        const padding = { top: 24, right: 18, bottom: 48, left: 54 };
        const chartWidth = width - padding.left - padding.right;
        const chartHeight = height - padding.top - padding.bottom;
        const maxValue = Math.max.apply(null, values.concat([1]));
        const gap = 10;
        const barWidth = Math.max(18, (chartWidth - gap * (values.length - 1)) / values.length);

        ctx.strokeStyle = "#dce4df";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padding.left, padding.top);
        ctx.lineTo(padding.left, padding.top + chartHeight);
        ctx.lineTo(padding.left + chartWidth, padding.top + chartHeight);
        ctx.stroke();

        values.forEach(function (value, index) {
            const x = padding.left + index * (barWidth + gap);
            const barHeight = (value / maxValue) * (chartHeight - 10);
            const y = padding.top + chartHeight - barHeight;

            ctx.fillStyle = "#177e72";
            ctx.fillRect(x, y, barWidth, barHeight);
            ctx.fillStyle = "#1e2528";
            ctx.font = "11px sans-serif";
            ctx.fillText(String(labels[index] || ""), x, padding.top + chartHeight + 18);
        });

        ctx.fillStyle = "#697579";
        ctx.font = "12px sans-serif";
        ctx.fillText(rupiah(maxValue), 8, padding.top + 10);
    }

    function setupOwnerNotifications() {
        const bell = document.querySelector(".js-owner-bell");
        const count = document.querySelector(".js-bell-count");
        const panel = document.querySelector(".js-bell-panel");
        const list = document.querySelector(".js-bell-list");
        const mark = document.querySelector(".js-mark-notifications");
        if (!bell || !count || !panel || !list) return;

        function render(data) {
            count.textContent = data.count || 0;
            if (!data.latest || !data.latest.length) {
                list.innerHTML = '<span class="muted">Belum ada aktivitas baru.</span>';
                return;
            }
            list.innerHTML = data.latest.map(function (item) {
                return '<div class="activity-item"><strong>' + escapeHtml(item.aksi) + '</strong><span>' +
                    escapeHtml(item.keterangan) + ' - ' + escapeHtml(item.waktu) + '</span></div>';
            }).join("");
        }

        function refresh() {
            fetch("/api/owner/notifications")
                .then(function (response) { return response.json(); })
                .then(render)
                .catch(function () {});
        }

        bell.addEventListener("click", function () {
            panel.hidden = !panel.hidden;
            if (!panel.hidden) refresh();
        });

        if (mark) {
            mark.addEventListener("click", function () {
                fetch("/api/owner/notifications/read", { method: "POST" })
                    .then(function () { refresh(); });
            });
        }

        refresh();
        window.setInterval(refresh, 10000);
    }

    function setupLogPolling() {
        const form = document.querySelector(".js-log-filter");
        const list = document.querySelector(".js-log-list");
        if (!form || !list) return;

        function refreshLogs() {
            const params = new URLSearchParams(new FormData(form));
            fetch(form.dataset.endpoint + "?" + params.toString())
                .then(function (response) { return response.json(); })
                .then(function (logs) {
                    if (!logs.length) {
                        list.innerHTML = '<p class="muted">Belum ada log aktivitas.</p>';
                        return;
                    }
                    list.innerHTML = logs.map(function (log) {
                        const admin = log.nama_admin || "Admin";
                        return '<div class="activity-item"><strong>' + escapeHtml(admin + " - " + log.aksi) +
                            '</strong><span>' + escapeHtml(log.keterangan + " - " + log.waktu) + '</span></div>';
                    }).join("");
                })
                .catch(function () {});
        }

        window.setInterval(refreshLogs, 8000);
    }

    function escapeHtml(value) {
        return String(value || "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }

    document.addEventListener("DOMContentLoaded", function () {
        setupRoleTabs();
        setupPasswordToggle();
        setupConfirmButtons();
        setupTransactionForms();
        setupStatusButtons();
        setupCharts();
        setupOwnerNotifications();
        setupLogPolling();
    });
})();
