# FinOps: проверка локального AWS API

Проект «ТехноМаркет», ЛР №9. Демонстрация выполняется в процессе Python посредством Moto mock_aws, с тестовыми credentials. Не требует AWS-аккаунта, Docker и карты. Никаких платных ресурсов.

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python finops_demo.py
python render_evidence.py
```

- [finops_demo.py](finops_demo.py) создаёт два mock EC2-инстанса с root EBS, проверяет метки и отрицательный пример, создаёт и считывает бюджет с четырьмя порогами, затем очищает окружение.
- [results.json](results.json) — данные реально выполненного запуска; идентификаторы и timestamp меняются при новом запуске.
- [finops_run.txt](finops_run.txt) — фактический stdout.
- [evidence.svg](evidence.svg) — визуализация этих ответов API, не скриншот AWS Console.
- [render_evidence.py](render_evidence.py) — воспроизводит SVG из JSON.

Moto не выполняет расчёт потребления и фактическую отправку писем. DescribeSubscribersForNotification в испытанной версии Moto не реализована; это ограничение записано в результатах. После всех проверок локальные ресурсы удалены. 
