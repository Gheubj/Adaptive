ADAPTIVE / MASTER ROADMAP 2.0




 ADAPTIVE
 Master Roadmap 2.0
 Полный E2E-план разработки open-source платформы
 локального inference.
 Local AI, optimized for your hardware.




   ФИКСИРОВАННЫЙ ПЛАН • 21 ЭТАП

   От текущего AdaptiveAI RC 0.1.0 до Adaptive 1.0: автоматическая настройка,
   управление ресурсами, Hugging Face, multi-GPU, передовые методы декодирования,
   собственные GPU-ядра и распределённый inference.

 Версия плана: 2.0 | 1 декабря 2026

 Статус: базовый план, реализация новой версии ещё не начата.

 Рабочее название: Adaptive. Имя пакета и права на публикацию подлежат проверке в Phase 0.




BASELINE PLAN | 01.12.2026                                                                   01
ADAPTIVE / MASTER ROADMAP 2.0




 01 / Продукт и границы
 Цель
 Убрать технический порог входа в локальный AI: пользователь выбирает задачу и
 получает оптимальную совместимую конфигурацию модели, движка и ускорений без
 ручного изучения параметров. Adaptive измеряет производительность и адаптируется к
 нагрузке компьютера.

 Пользовательский путь
 install → setup → recommend / import → pull → tune → run → monitor → explain → update

   Принцип                      Требование

   Zero configuration           Автоматический безопасный профиль; расширенные настройки
                                доступны, но не обязательны.

   Local-first                  Локальный inference без облачной зависимости; сеть нужна только для
                                согласованных загрузок/обновлений и опциональных функций.

   Performance + quality        Скорость, качество, память, отзывчивость и энергия измеряются
                                совместно.

   Modular / engine-agnostic    Только необходимые движки и пакеты; capability-driven интеграция.

   Resource-aware               Управление собственными AI-процессами; сохранение отзывчивости
                                обычных приложений.

   Transparency                 Измерения, причины выбора, ограничения, fallback и открытые
                                результаты.



    ВНЕ ОБЯЗАТЕЛЬНОГО ЯДРА

    Облачный BYOK, коммерческие тарифы, семантический облачный роутинг,
    собственный публичный API и HTTP-сервер. Старые исследования архивируются.
    Внутренний loopback-интерфейс runtime допустим; внешние интеграции только
    опционально.




BASELINE PLAN | 01.12.2026                                                                            02
ADAPTIVE / MASTER ROADMAP 2.0




 02 / Правила исполнения
   ПРАВИЛО ПЕРЕХОДА

   Идём строго по Phase 0 → Phase 20. Начинаем следующую фазу только после отчёта,
   выполнения обязательных критериев текущей фазы и решения владельца.
   Подготовка документации или сбор данных заранее не означает реализацию будущих
   модулей.


   Статус                       Значение

   NOT STARTED                  Работы ещё не начаты.

   IN PROGRESS                  Разработка строго внутри текущей фазы.

   BLOCKED                      Не хватает железа, прав, зависимости или доказательства; блокер
                                записан.

   GO                           Обязательные критерии выполнены, подтверждены тестами и
                                артефактами.

   GO / RESEARCH NO-GO          Обязательная инфраструктура готова, экспериментальная гипотеза не
                                подтверждена; модуль остаётся research-only. Только после явного
                                решения владельца.

   NO-GO                        Обязательный критерий не выполнен. Следующая фаза не начинается.


 Обязательный цикл
 1. Зафиксировать baseline, scope и критерии до реализации. 2. Реализовать
 минимальный рабочий инкремент. 3. Запустить unit, integration и реальные hardware
 tests. 4. Сравнить с baseline и оформить ограничения. 5. Обновить PROGRESS.md,
 DECISIONS.md, документацию и отчёт фазы. 6. Получить решение GO/NO-GO.

 Управление изменениями
 Новые идеи записываются в backlog, а не добавляются в текущий этап. Изменение
 порядка, обязательного scope или критерия требует отдельного ADR и явного одобрения
 владельца; история версий roadmap сохраняется. Исправление блокирующего дефекта
 допустимо в текущем scope. Нельзя заменять реальный hardware test моками, объявлять
 эксперимент стабильным или скрывать отрицательные результаты.




BASELINE PLAN | 01.12.2026                                                                          03
ADAPTIVE / MASTER ROADMAP 2.0




 03 / Архитектура
 Control plane
 Hardware profiler, capability registry, model registry, runtime selector, optimization planner,
 resource scheduler, performance predictor, configuration и diagnostics. Управляющий слой
 выбирает конфигурацию, не выполняя тяжёлые тензорные операции.

   Уровень                      Состав

   User experience              CLI / TUI / desktop / optional integrations

   Control plane                Hardware, models, capabilities, planner, scheduler, telemetry

   Optimization                 AutoTune, memory, parallelism, decoding, caching, quantization, context,
                                energy

   Runtime adapters             llama.cpp, ExLlamaV3, MLX, vLLM, SGLang, KTransformers и другие

   Compute plane                CUDA, ROCm, Vulkan, Metal, SIMD, FlashInfer, Triton, TileLang, custom kernels

   Hardware                     CPU, GPU, iGPU, NPU, RAM/VRAM, SSD, network

   Feedback                     Benchmark evidence → profile cache → reoptimization


 Adaptive Optimization Controller (AOC)
 Detect → enumerate → compatibility filter → memory estimate → benchmark → select →
 execute → observe → reoptimize. Выбор зависит от модели, runtime, формата, контекста,
 ресурсов, драйвера и нагрузки. Любая конфигурация имеет fallback. Переключение
 учитывает стоимость перезагрузки, состояние запросов, hysteresis и cooldown.

 Целевая функция
 Оптимизировать prefill/decode, TTFT и полезную производительность при ограничениях
 RAM/VRAM, качества, температуры, энергии и отзывчивости ПК. Для разных профилей
 приоритеты различаются. Сначала измеряем и отбрасываем несовместимые
 конфигурации, затем выбираем Pareto-профиль.




BASELINE PLAN | 01.12.2026                                                                                 04
ADAPTIVE / MASTER ROADMAP 2.0




 04 / Карта фаз
   Этап     Название                                                       Релиз        Стр.

   00       Project Reboot                                                 0.1          6

   01       Hardware Intelligence                                          0.1          7

   02       Benchmark Engine                                               0.2          8

   03       Runtime Management                                             0.2          9

   04       Automatic Inference Tuning                                     0.3          10

   05       Adaptive Resource Management                                   0.4          11

   06       Model Hub & Hugging Face                                       0.5          12

   07       Multi-Runtime Intelligence                                     0.6          13

   08       Heterogeneous Computing                                        0.7          14

   09       Multi-GPU Optimization                                         0.7          15

   10       Advanced Decoding & Caching                                    0.8          16

   11       Advanced Memory Engine                                         0.9          17

   12       Quantization Toolkit                                           0.9          18

   13       Adaptive Kernels                                               0.10         19

   14       Adaptive Native Runtime                                        0.11         20

   15       Workload-Aware Acceleration                                    0.12         21

   16       Context Optimization                                           0.12         22

   17       Local Agent Acceleration                                       0.13         23

   18       Distributed Inference                                          0.14         24

   19       Community Benchmark Database                                   0.15         25

   20       Production Experience & Adaptive 1.0                           1.0          26


 Начальный статус всех фаз новой версии: NOT STARTED. Текущий RC прежнего AdaptiveAI не является
 завершённой Phase 0.




BASELINE PLAN | 01.12.2026                                                                         05
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 00 / RELEASE 0.1


 Project Reboot
 Зависимость: Текущий AdaptiveAI RC 0.1.0; исходный код пока не проаудирован.

 Чистый локальный продукт без обязательного публичного
 API.
 Порядок реализации

 0.1 Снять inventory дерева, зависимостей, CLI, тестов, лицензий, размеров сборок и
 текущих результатов smoke test; записать baseline commit.

 0.2 Сохранить старый роутер, научные артефакты и данные в локальном теге/ветке
 legacy; проверить, что архив воспроизводим. Не публиковать архив без проверки прав и
 секретов.

 0.3 Переименовать бренд и CLI в Adaptive; проверить доступность имени пакета и
 конфликт команд. Убрать облачные провайдеры, семантический/TF-IDF роутинг, ценовые
 метрики, API-сервер и SDK из обязательного ядра.

 0.4 Сохранить llama.cpp adapter, lifecycle, hardware inspect, TOML/Pydantic, обработку
 таймаутов и CI; внутренний llama-server допустим, только loopback.

 0.5 Ввести минимальный контракт runtime, модель конфигурации, миграцию старых
 настроек и новую документацию. Не создавать пустые модули будущих фаз.

 0.6 Запустить unit/integration suite, реальный локальный inference и сборку пакета.
 Зафиксировать результаты и оставшиеся проблемы.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Legacy snapshot проверен; нет облачных обязательных зависимостей; CLI
   doctor/hardware/run работает; один реальный GGUF smoke test успешен; тесты и
   сборка проходят; лицензия/атрибуция проверены до публикации.

 Артефакты: AUDIT.md; MIGRATION.md; ARCHITECTURE.md; MASTER_ROADMAP.md; baseline test report;
 release checklist.




BASELINE PLAN | 01.12.2026                                                                      06
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 01 / RELEASE 0.1


 Hardware Intelligence
 Зависимость: Phase 0

 Воспроизводимый аппаратный профиль и детектор
 возможностей.
 Порядок реализации

 1.1 Определять CPU, SIMD, физические ядра, NUMA, RAM, swap, GPU/iGPU, VRAM, shared
 memory, диски, ОС, драйверы и версии библиотек.

 1.2 Проверять доступность CUDA, ROCm, Vulkan, Metal, SYCL/OpenVINO и CPU backend
 фактическим probe, а не только названием устройства.

 1.3 Измерять bandwidth RAM, доступных GPU и передач CPU–GPU; PCIe/P2P и GPU–GPU при
 наличии; учитывать частоты, питание, температуру.

 1.4 Разделить постоянный hardware fingerprint и динамический resource snapshot;
 неизвестные метрики маркировать unknown, не выдумывать.

 1.5 Реализовать кэш профилей и инвалидировать при изменении драйвера, устройства
 или runtime. Добавить doctor с понятными рекомендациями.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   На локальной Linux/CPU машине профиль корректен; отсутствующие GPU не ломают
   команды; microbenchmark имеет повторяемость и записывает окружение; есть fixture
   для остальных платформ без заявления о реальной поддержке.

 Артефакты: hardware schema; capability registry v1; doctor; hardware inspect/benchmark; probe fixtures.




BASELINE PLAN | 01.12.2026                                                                                 07
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 02 / RELEASE 0.2


 Benchmark Engine
 Зависимость: Phase 1

 Единый протокол измерения скорости, качества и влияния на
 систему.
 Порядок реализации

 2.1 Создать фиксированные workload manifests: короткий/длинный prefill, decode,
 интерактивный batch 1, concurrency, код, документы, агенты.

 2.2 Измерять TTFT, TPOT/ITL, prefill/decode TPS, end-to-end latency, RAM/VRAM, swap, PSI,
 ошибки, cache hit и draft acceptance; энергию только при доступном измерителе.

 2.3 Разделить cold/warm runs; фиксировать model revision, tokenizer, template, seed,
 runtime commit, параметры, драйвер, фоновые нагрузки.

 2.4 Ввести повторения, прогрев, случайный порядок конфигураций, интервалы
 неопределённости; исключать невалидные замеры с явной причиной.

 2.5 Добавить quality suite и desktop sentinel (задержка CPU/I/O и сценарии реальных
 приложений); хранить raw JSONL/Parquet и итоговый отчёт.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Две конфигурации одной модели сравниваются end-to-end; повторяемость измерена;
   результаты содержат provenance; ни один mock не выдаётся за hardware benchmark.

 Артефакты: BENCHMARK_PROTOCOL.md; workloads; runner; raw schema; compare command; baseline report.




BASELINE PLAN | 01.12.2026                                                                            08
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 03 / RELEASE 0.2


 Runtime Management
 Зависимость: Phase 2

 Единый менеджер движков и установка без ручного подбора
 сборок.
 Порядок реализации

 3.1 Определить RuntimeAdapter: capabilities, validate, estimate, load, generate, benchmark,
 update, unload; возвращать unsupported явно.

 3.2 Переработать llama.cpp adapter; обеспечить streaming, отмену, timeout, health check,
 lifecycle и очистку дочерних процессов.

 3.3 Создать каталог закреплённых проверенных сборок, checksum, platform constraints,
 изоляцию зависимостей и локальный кеш.

 3.4 Добавить установку только нужного backend с согласием, rollback, offline reuse,
 диагностику несовместимых драйверов и отказ без изменения системы.

 3.5 Проверять единый формат конфигурации, версию бинарника и совместимость
 модели/токенизатора. Внешний сервер/API не входит в ядро.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Чистая установка на целевой платформе; реальный запуск и отмена; повреждённый
   бинарник отклоняется; rollback и повторное использование кеша работают.

 Артефакты: RUNTIME_SPEC.md; artifact manifest; llama.cpp adapter; installer; lifecycle integration tests.




BASELINE PLAN | 01.12.2026                                                                                   09
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 04 / RELEASE 0.3


 Automatic Inference Tuning
 Зависимость: Phase 3

 Первый основной релиз: измеримое ускорение без ручной
 настройки.
 Порядок реализации

 4.1 Построить space для threads, affinity, batch/ubatch, GPU layers, backend, FlashAttention,
 KV precision, mmap, NUMA; фиксировать пользовательский контекст и качество.

 4.2 Отсеивать несовместимые и потенциально не помещающиеся конфигурации;
 ограничивать время, память и число проб; отмена и cooldown.

 4.3 Сравнить эвристический baseline, random search, TPE/Optuna и successive halving;
 начать с простого контроллера и добавлять сложность по результатам.

 4.4 Сохранять Pareto-профили speed/balanced/desktop/energy; учитывать uncertainty,
 кешировать по fingerprint; перепроверять лучшие кандидаты независимыми прогонами.

 4.5 Реализовать quick/standard/deep с бюджетом времени; вывести объяснение и baseline
 vs tuned. Не менять модель без согласия.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   На реальном CPU наборе есть воспроизводимый выигрыш хотя бы в части сценариев;
   там, где выигрыш не доказан, сохраняется default; нет ухудшения качества сверх
   порога; OOM испытания безопасно ограничены.

 Артефакты: OPTIMIZER_SPEC.md; adaptive tune/compare/explain; Pareto cache; report default vs tuned vs
 manual.




BASELINE PLAN | 01.12.2026                                                                               10
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 05 / RELEASE 0.4


 Adaptive Resource Management
 Зависимость: Phase 4

 Сохранить отзывчивость ПК при изменении нагрузки.
 Порядок реализации

 5.1 Собирать RAM/VRAM, swap, CPU/GPU, PSI, I/O, thermal, battery; работать с доступными
 системными механизмами (Linux cgroups v2, nice/ionice).

 5.2 Управлять только своими процессами: admission, concurrency, приоритет, пауза
 новых фоновых задач, unload idle model; не убивать приложения пользователя.

 5.3 Ввести FSM normal/elevated/high/critical/recovery, hysteresis, cooldown, лимит
 переключений, объяснение действий.

 5.4 Разделить live-настройки и изменения с перезапуском runtime; перезапускать только
 на безопасной границе, не терять незавершённый запрос без явного статуса.

 5.5 Сравнить static/default, фиксированные cgroups и feedback controller под
 воспроизводимой конкурирующей нагрузкой; измерить desktop p95 и качество
 обслуживания AI.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Доказано снижение desktop latency/pressure в поддерживаемом сценарии; лимит AI
   degradation зафиксирован; нет аварий других приложений в тестах; recovery и ручное
   отключение контроллера проверены.

 Артефакты: RESOURCE_MANAGER_SPEC.md; adaptive monitor; pressure policy; desktop benchmark; fail-safe
 tests.




BASELINE PLAN | 01.12.2026                                                                              11
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 06 / RELEASE 0.5


 Model Hub & Hugging Face
 Зависимость: Phase 5

 Выбор, загрузка и запуск модели для новичка без
 технических знаний.
 Порядок реализации

 6.1 Интегрировать huggingface_hub: поиск, model card/metadata, файлы, архитектура,
 лицензия, revision, GGUF/SafeTensors; отсутствие поля трактовать как unknown.

 6.2 Создать onboarding по задаче, языку, контексту, качеству/скорости, бюджету памяти
 и диска; предложить best quality/recommended/fast/lightweight.

 6.3 Проверять размер весов плюс KV/overhead/reserve; ранжировать по совместимости и
 проверенным task/bench данным, не только downloads; явно показывать uncertainty.

 6.4 Поддержать pinned revisions, checksum при наличии, resume, import, cache dedup,
 gated models с явным согласием; не исполнять remote code по умолчанию.

 6.5 Связать recommend → pull → tune → run; разрешить полностью пропустить onboarding
 и импортировать свою модель.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Новый пользователь проходит полный путь на целевой машине; несовместимые
   модели исключены; недостаток места выявляется до загрузки; офлайн запуск
   загруженного работает.

 Артефакты: MODEL_HUB_SPEC.md; adaptive setup/recommend/search/pull/models; local registry; onboarding
 tests.




BASELINE PLAN | 01.12.2026                                                                               12
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 07 / RELEASE 0.6


 Multi-Runtime Intelligence
 Зависимость: Phase 6

 Выбор наиболее эффективного движка для модели и
 оборудования.
 Порядок реализации

 7.1 В порядке доступности железа добавить ExLlamaV3, MLX-LM, ik_llama.cpp, vLLM,
 SGLang, KTransformers; TensorRT-LLM, OpenVINO/ONNX/MLC как последующие адаптеры
 после проверки.

 7.2 Нормализовать capabilities, streaming, stop, chat templates, error reporting, ресурсы и
 версии; не притворяться, что все движки имеют одинаковые функции.

 7.3 Создать engine selection: compatibility → prediction → real benchmark. Учитывать
 стоимость загрузки другого формата и установки backend.

 7.4 Разделить сравнения одинаковых весов/точности и сравнения качества при
 различных квантизациях; не выдавать замену модели за speedup.

 7.5 Ввести fallback на последний рабочий backend, изолированные окружения и
 автоматическую проверку совместимости обновлений.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Хотя бы два реально протестированных runtime проходят общие contract tests; выбор
   подтверждён парными замерами; неподдерживаемые платформы явно отмечены;
   rollback работает.

 Артефакты: runtime matrix; adapter test suite; selection report; optimization pack registry.




BASELINE PLAN | 01.12.2026                                                                      13
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 08 / RELEASE 0.7


 Heterogeneous Computing
 Зависимость: Phase 7

 Эффективное использование CPU, GPU, iGPU и общей памяти.
 Порядок реализации

 8.1 Моделировать bandwidth, compute, VRAM/RAM, PCIe, NUMA, shared memory и
 стоимость перемещения; не считать shared RAM независимой VRAM.

 8.2 Интегрировать поддерживаемые CPU/GPU layer offload, pinned buffers, mmap/prefetch
 и async transfers через adapters.

 8.3 Исследовать placement MoE experts (KTransformers) и сравнить CPU-only, GPU-only,
 hybrid; учитывать cold load и decode.

 8.4 Перебирать допустимые размещения и проверять реальным benchmark;
 динамическая смена placement только если поддержана runtime или через безопасный
 reload.

 8.5 Сохранять профиль размещения и объяснение ограничений; не обещать высокую
 скорость при сильном offload на SSD.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Реальный hybrid benchmark подтверждает приемлемую работу модели, не
   помещающейся в VRAM, либо показывает преимущество по скорости/памяти; fallback
   на CPU и отказ при нехватке ресурсов проверены.

 Артефакты: placement planner; hybrid workload suite; CPU/GPU memory model; report.




BASELINE PLAN | 01.12.2026                                                               14
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 09 / RELEASE 0.7


 Multi-GPU Optimization
 Зависимость: Phase 8

 Автоматическое распределение вычислений между GPU,
 включая неоднородные.
 Порядок реализации

 9.1 Определять топологию, PCIe/NVLink/P2P, bandwidth/latency и особенности отдельных
 GPU; проверять NCCL/RCCL при поддержке.

 9.2 Генерировать кандидаты single GPU, layer split, tensor/pipeline/expert parallel, replicas,
 CPU+GPU, draft на второй GPU; не использовать неподдерживаемые комбинации.

 9.3 Оптимизировать размещение слоёв/тензоров с учётом VRAM, compute и
 коммуникаций; измерять prefill и decode отдельно.

 9.4 Проверять сценарии batch 1 и concurrency, длинный контекст, внешнюю GPU
 нагрузку; учитывать memory fragmentation.

 9.5 Реализовать topology-aware planner и fallback при отключении устройства/ошибке;
 single GPU должен оставаться кандидатом.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   На реальном multi-GPU стенде пройдены тесты как минимум двух допустимых
   стратегий; planner сравнен с default и ручным split; отсутствие прироста честно
   фиксируется.

 Артефакты: parallel planner; topology schema; adaptive explain placement; multi-GPU benchmark report.




BASELINE PLAN | 01.12.2026                                                                               15
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 10 / RELEASE 0.8


 Advanced Decoding & Caching
 Зависимость: Phase 9

 Автоматический выбор ускорения prefill и decode под
 нагрузку.
 Порядок реализации

 10.1 Интегрировать доступные draft-model, n-gram, suffix/prompt lookup, EAGLE, MTP и
 экспериментальные DFlash-подходы только для совместимых моделей.

 10.2 Оценивать draft memory, tokenizer compatibility, acceptance, cost per accepted token,
 TTFT и TPOT; проверять корректность алгоритма и sampling semantics.

 10.3 Настраивать speculative length/strategy, отключать при низкой выгоде; учитывать
 задержки переключений и состояние кеша.

 10.4 Использовать prefix/radix caching, chunked prefill, continuous batching, CUDA/HIP
 graphs и оптимизированный attention через capabilities runtime.

 10.5 Проверять cache isolation, invalidation и границы диалогов; сравнивать standard
 decode и разные режимы на фиксированных workload.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Ускорение подтверждено end-to-end на подходящих задачах; нет скрытого изменения
   sampling/качества; adaptive fallback отключает невыгодные оптимизации.

 Артефакты: speculation controller; cache policy; acceptance telemetry; compatibility registry; decoding report.




BASELINE PLAN | 01.12.2026                                                                                         16
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 11 / RELEASE 0.9


 Advanced Memory Engine
 Зависимость: Phase 10

 Запуск больших моделей при ограничениях памяти и
 управление кешами.
 Порядок реализации

 11.1 Создать estimator весов, KV-cache, буферов, allocator overhead и системного резерва;
 отдельно моделировать shared memory и concurrency.

 11.2 Интегрировать paged KV, KV quantization, eviction/offload и memory pools через
 поддерживаемые runtime; проверять корректность кеширования.

 11.3 Исследовать tiered VRAM/RAM/SSD, selective offloading, prefetch и expert cache;
 измерять I/O, stalls и реальную скорость.

 11.4 Реализовать admission controller, reserve, pressure prediction и режим Large Model с
 минимальной допустимой скоростью.

 11.5 Экспериментировать с собственным алгоритмом eviction/placement только при
 доступе к allocator/runtime internals; применять fallback на безопасный профиль.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Оценка памяти откалибрована на независимых запусках; режим Large Model не
   обещает невозможное; есть проверенный выигрыш по памяти/успешности либо
   формальный NO-GO для экспериментального пути.

 Артефакты: memory estimator; admission policies; cache/offload benchmark; memory safety report.




BASELINE PLAN | 01.12.2026                                                                         17
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 12 / RELEASE 0.9


 Quantization Toolkit
 Зависимость: Phase 11

 Подбор или создание оптимальной точности под память и
 качество.
 Порядок реализации

 12.1 Поддержать выбор готовых GGUF K/I, AWQ, GPTQ, EXL3 и иных форматов по
 совместимости; FP8/NVFP4/MXFP4 только при доступных ядрах и архитектурах.

 12.2 Организовать conversion и quantization через закреплённые инструменты; сохранять
 исходную ревизию, калибровочные данные/лицензии и параметры.

 12.3 Разделить weight/activation/KV precision; исследовать mixed precision и
 importance-aware bit allocation.

 12.4 Валидировать perplexity и task quality на отдельной выборке; проверять
 speed/memory/quality Pareto, не считать более низкую битность автоматически быстрее.

 12.5 Сделать adaptive quantize с target-memory/quality constraints, dry-run, оценкой диска
 и возможностью отката.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Хотя бы один реальный end-to-end путь конверсии валиден; итоговый профиль
   проходит quality gate; сравнение с готовыми квантизациями воспроизводимо.

 Артефакты: quantization planner; conversion manifest; quality suite; quantize command; results.




BASELINE PLAN | 01.12.2026                                                                         18
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 13 / RELEASE 0.10


 Adaptive Kernels
 Зависимость: Phase 12

 Собственные низкоуровневые ускорения с реальным вкладом
 в inference.
 Порядок реализации

 13.1 Профилировать runtime (Nsight Systems/Compute, rocprofiler, perf) и выбрать
 реальные bottlenecks batch 1, prefill, MoE; начать с RMSNorm, residual+RMSNorm, RoPE,
 SwiGLU для инфраструктуры.

 13.2 Построить Triton/TileLang harness; correctness against reference, dtype/shape/stride
 tests, numerical tolerance, warmup/JIT и benchmark baselines (FlashInfer, CUTLASS, Marlin,
 нативные ядра).

 13.3 Исследовать quantized GEMV/GEMM, fused dequantization, KV quantization, decode
 attention, sampling, MoE; CUDA/HIP/Metal/SIMD добавлять при подтверждённом bottleneck.

 13.4 Автотюнить tiles, warps, stages, layouts, vectorization, split-K; кешировать по
 архитектуре/shape/dtype/версии. Измерять register/shared memory pressure.

 13.5 Встроить dispatch в совместимый runtime через расширение, нативный binding или
 собственный executor; обычный llama.cpp не использует Triton автоматически.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Есть реальная GPU; correctness и fallback проверены; хотя бы одно ядро быстрее
   сильного baseline и даёт end-to-end выигрыш либо остаётся research-only.
   Microbenchmark без E2E не считается успехом продукта.

 Артефакты: KERNEL_DEVELOPMENT.md; kernel library; correctness suite; profiler traces; dispatch registry;
 upstream patch/adapter.




BASELINE PLAN | 01.12.2026                                                                                  19
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 14 / RELEASE 0.11


 Adaptive Native Runtime
 Зависимость: Phase 13

 Экспериментальный runtime для оптимизаций, недоступных в
 готовых движках.
 Порядок реализации

 14.1 Сначала обосновать необходимость своего runtime через ограничения integration и
 профилирование; если нет преимущества, зафиксировать NO-GO и сохранить research
 prototype.

 14.2 Создать эталонный executor CPU/PyTorch одной transformer архитектуры;
 tokenizer/template, model loader, tensor abstraction, graph, sampler, numerical parity.

 14.3 Добавить Triton/CUDA executor, low-bit weights, allocator/KV-cache, prefill/decode и
 графы; интегрировать собственные ядра с fallback.

 14.4 Последовательно добавить batching, speculative decoding, multi-GPU, MoE и CPU/GPU
 только при отдельном correctness/performance gate.

 14.5 Сравнить со зрелыми движками на одинаковых моделях; не объявлять production
 backend, пока не выполнены надёжность, качество и performance gates.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Проверен минимальный executor и экспериментальный E2E; production adoption только
   при доказанном выигрыше; если гипотеза не подтверждена, runtime явно остаётся
   research-only.

 Артефакты: native design; reference executor; parity tests; performance report; GO/NO-GO decision.




BASELINE PLAN | 01.12.2026                                                                            20
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 15 / RELEASE 0.12


 Workload-Aware Acceleration
 Зависимость: Phase 14

 Выбор оптимизаций по типу нагрузки, а не только железу.
 Порядок реализации

 15.1 Ввести workload profile: prefill/decode lengths, concurrency, повторяемость префиксов,
 latency/throughput SLA, task type.

 15.2 Разделить интерактивный чат, код, документы, agents, reasoning, embeddings и
 translation; embeddings подключать отдельным контрактом при необходимости.

 15.3 Использовать правила и накопленные измерения для выбора
 caching/batching/speculation/runtime profile; ML только если улучшает holdout.

 15.4 Измерять overhead классификатора, цену переключения и regret относительно
 oracle; не логировать пользовательские промпты без явного согласия.

 15.5 Калибровать confidence и возвращаться к проверенному профилю при
 неопределённости.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   На замороженных workload профилях выбор не хуже простого baseline в пределах
   заранее заданного допуска; выигрыш и overhead отражены отдельно.

 Артефакты: workload schema; policy evaluator; held-out benchmark; decision traces.




BASELINE PLAN | 01.12.2026                                                                 21
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 16 / RELEASE 0.12


 Context Optimization
 Зависимость: Phase 15

 Снизить вычисления за счёт эффективного использования
 контекста.
 Порядок реализации

 16.1 Сначала реализовать безопасные преобразования: prefix reuse, дедупликация
 подтверждённых дубликатов, оценка токенов, context budget с явными ограничениями.

 16.2 Добавить opt-in retrieval, tool schema selection, code context selection, compaction и
 semantic compression; сохранить важные инструкции и возможность полного контекста.

 16.3 Отдельно проверять tasks с длинным контекстом, точные цитаты, code edits и
 multi-turn; не оценивать только процент удалённых токенов.

 16.4 Сравнить task success, TTFT, память и время E2E при разных budget; обеспечить
 fallback при недостаточном качестве.

 16.5 Дать пользователю прозрачность изменений, отмену и запрет семантического
 сжатия по умолчанию там, где потеря информации критична.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Сокращение вычислений подтверждено на конкретном task set, качество проходит
   заранее утверждённый non-inferiority gate; исходный запрос доступен для fallback.

 Артефакты: context policy; compression tests; opt-in settings; task-level report.




BASELINE PLAN | 01.12.2026                                                                     22
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 17 / RELEASE 0.13


 Local Agent Acceleration
 Зависимость: Phase 16

 Повысить эффективность маленьких моделей в реальных
 агентских задачах.
 Порядок реализации

 17.1 Интегрировать constrained/grammar decoding, schema validation, deterministic tools и
 bounded retries; контролировать timeout и budget.

 17.2 Добавить decomposition, loop detection, result checks и адаптивный context; sandbox и
 явные разрешения для операций с файлами/системой.

 17.3 Исследовать local model cascades и использовать старый router только как
 опциональный исследовательский компонент после аудита.

 17.4 Оценивать task success/time/energy/tokens, а не только корректность JSON;
 использовать фиксированные multi-turn задания и сильные baselines.

 17.5 Поддержать локальные integrations через опциональный адаптер; публичный API не
 возвращать в обязательное ядро без отдельного изменения roadmap.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Реальные agent tasks выполнены надёжнее или дешевле baseline; поведение при
   ошибках, разрешения и лимиты проверены; нет облачной обязательной зависимости.

 Артефакты: agent toolkit; sandbox contract; task suite; integration docs; reliability report.




BASELINE PLAN | 01.12.2026                                                                       23
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 18 / RELEASE 0.14


 Distributed Inference
 Зависимость: Phase 17

 Безопасное объединение устройств в локальной сети.
 Порядок реализации

 18.1 Сначала сравнить распределение независимых запросов и модельное
 распределение; изучить EXO и другие совместимые runtime как baseline.

 18.2 Ввести opt-in node discovery, authentication, transport protection, permissions и network
 profile; default loopback, сеть только после разрешения.

 18.3 Планировать model placement, replicas, pipeline parallel, кеши и prefill/decode
 разделение при поддержке; учитывать latency/bandwidth, неоднородность и churn.

 18.4 Добавить retry/failure recovery, идемпотентность, ограничение очередей и отказ при
 несовместимых узлах; не обещать ускорение через медленную сеть.

 18.5 Реальный стенд из нескольких устройств; сравнение single-node, routing и split
 model; пользователь явно контролирует передачу данных.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   На реальной сети пройдены сценарии discovery/auth/run/failure; эффективность
   измерена; неверифицированные узлы не получают данные; распределение
   отключается при отсутствии выгоды.

 Артефакты: cluster spec; node agent; network profiler; adaptive cluster; multi-node benchmark.




BASELINE PLAN | 01.12.2026                                                                        24
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 19 / RELEASE 0.15


 Community Benchmark Database
 Зависимость: Phase 18

 Открытые аппаратные данные и предсказание
 производительности.
 Порядок реализации

 19.1 Стабилизировать публичную schema: hardware fingerprint без серийных номеров,
 model revision, runtime, config, raw metrics, uncertainty, workload id.

 19.2 Сделать локальный экспорт и добровольный upload; исключить промпты, файлы,
 IP/идентификаторы из публикуемых данных; предусмотреть удаление вклада.

 19.3 Валидировать schema, provenance, выбросы, дубликаты и версии; не смешивать
 несовместимые тесты. Опубликовать лицензию данных и методологию.

 19.4 Создать веб-каталог с фильтрами и сравнениями; backend сервиса отдельно от
 локального core, локальная работа не зависит от сайта.

 19.5 Обучить predictor (аналитический baseline, LightGBM/CatBoost при пользе); holdout по
 hardware/model families, uncertainty и fallback на benchmark.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Публичный датасет имеет валидацию и документацию; privacy/consent проверены;
   predictor превосходит простую оценку на независимых группах либо не включается в
   stable.

 Артефакты: dataset schema; export/upload tools; website; predictor; data card; validation report.




BASELINE PLAN | 01.12.2026                                                                           25
ADAPTIVE / MASTER ROADMAP 2.0



 PHASE 20 / RELEASE 1.0


 Production Experience & Adaptive
 1.0
 Зависимость: Phase 19

 Стабильная интегрированная платформа с простым
 пользовательским сценарием.
 Порядок реализации

 20.1 Сделать CLI/TUI и desktop (Tauri/React при подтверждённой целесообразности):
 discover, models, chat, hardware, tuning, monitoring, benchmarks, cluster, explain.

 20.2 Подготовить native installers/пакеты для реально проверенных Linux, Windows,
 macOS; signed releases, checksum, SBOM, rollback, upgrade/migration и offline reuse.

 20.3 Ввести Stable/Preview/Research/Nightly; новые оптимизации проходят capability,
 correctness, quality, benchmark и integration gates до stable.

 20.4 Провести onboarding tests новичков, accessibility, error recovery, security review,
 hardware CI, regression benchmarks и документацию контрибьюторов.

 20.5 Проверить полный путь install → recommend/import → tune → run → adapt → explain →
 update/uninstall; опубликовать матрицу подтверждённой поддержки и ограничения.

   GATE / КРИТЕРИЙ ЗАВЕРШЕНИЯ

   Все обязательные stable сценарии проверены на заявленных платформах; известные
   дефекты и research-only модули указаны; лицензии, security, reproducibility и rollback
   выполнены; релиз одобрен владельцем.

 Артефакты: installers; user guide; support matrix; release notes; SBOM; regression suite; Adaptive 1.0 release
 report.




BASELINE PLAN | 01.12.2026                                                                                        26
ADAPTIVE / MASTER ROADMAP 2.0




 05 / Каталог технологий
 Реестр кандидатов, а не заявление о реализованной поддержке. В каждой фазе
 необходимо сверить актуальные версии, лицензии, API, архитектуры и ограничения по
 официальной документации.

   Категория                    Технологии / кандидаты

   Inference engines            llama.cpp, ik_llama.cpp, ExLlamaV3, MLX-LM, vLLM, SGLang, KTransformers,
                                TensorRT-LLM, ONNX Runtime GenAI, OpenVINO, MLC LLM; LiteRT-LM/WebLLM
                                как исследовательские адаптеры.

   Attention / GEMM / MoE       FlashAttention 2/3/4, FlashInfer, FlashMLA, Flash-Decoding, CUTLASS/CuTe
                                DSL, DeepGEMM, Marlin, AMD AITER; проверить архитектурную
                                совместимость.

   Compilers / kernels          Triton, TileLang, CUDA C++, HIP, Metal, SIMD, LLVM, torch.compile, fusion,
                                persistent kernels, CUDA/HIP graphs.

   Decoding                     Draft model, EAGLE, MTP, DFlash, n-gram, suffix, prompt lookup,
                                self-speculation, dynamic speculation, parallel sampling.

   Memory / caching             PagedAttention, RadixAttention, prefix cache, chunked prefill, KV
                                quantization/eviction/offload, memory mapping, pinned buffers, prefetch,
                                expert caching, unified memory, sliding window.

   Quantization                 GGUF K/I, GPTQ, AWQ, EXL3, INT8/4, FP8, NVFP4, MXFP4, W4A8/W4A16, mixed
                                precision, importance-aware.

   Parallelism                  Tensor, pipeline, layer, expert, data, context parallel; CPU offload, NCCL/RCCL,
                                PCIe P2P, overlap, prefill/decode disaggregation, distributed execution.


 Приоритет технологии определяют не новизна и маркетинг, а воспроизводимый E2E выигрыш,
 совместимость и стоимость сопровождения.




BASELINE PLAN | 01.12.2026                                                                                    27
ADAPTIVE / MASTER ROADMAP 2.0




 06 / Out-of-the-box доставка
 Optimization Packs
 Минимальный core устанавливается первым. По hardware fingerprint и capability probe
 Adaptive предлагает только совместимые сборки и зависимости. Установка больших
 компонентов, драйверов и сетевые загрузки требуют согласия.

   Пакет                        Кандидаты (целевая поддержка)

   CPU                          llama.cpp, AVX2/AVX-512/AMX/NEON при наличии, NUMA, thread tuning.

   NVIDIA                       CUDA, GGUF/EXL3, FlashAttention/FlashInfer, Triton и совместимые low-bit
                                kernels.

   AMD                          ROCm/HIP/Vulkan, AITER и Triton при поддержке.

   Intel                        CPU, SYCL/OpenVINO, Arc/XMX, совместимые NPU exports.

   Apple                        MLX-LM, Metal, unified memory.

   Multi-GPU / MoE              Topology planner, parallel modes, KTransformers/совместимые runtime.

   Distributed                  EXO или совместимые node/runtime adapters.


 Контракт реестра оптимизаций
 id; version; source; license; checksum; supported OS/GPU/driver/runtime/model format;
 memory constraints; incompatibilities; numerical tolerance; benchmark evidence; fallback;
 release channel. Проверять актуальность кеша при смене драйвера, модели или движка.

   Канал                        Правило

   Stable                       Только проверенные E2E оптимизации с fallback.

   Preview                      Ограниченная поддержка, явное включение.

   Research / Nightly           Эксперименты и новые сборки; не default.




BASELINE PLAN | 01.12.2026                                                                                 28
ADAPTIVE / MASTER ROADMAP 2.0




 07 / Методология и метрики
   Категория                    Измеряем

   Inference                    TTFT, TPOT, ITL, prefill/decode TPS, E2E latency, p50/p95/p99, throughput,
                                cold/warm start.

   Ресурсы                      Peak RAM/VRAM, swap, PSI, I/O, GPU/CPU load, OOM, температурные
                                ограничения, энергия на токен/задачу при наличии.

   Качество                     Accuracy/task success, perplexity где применимо, численная корректность,
                                сохранение sampling semantics.

   Оптимизатор                  Tuning time, trials, regret относительно oracle, selection overhead, fallback
                                rate.

   Система                      Desktop p95 latency, recovery time, ошибки и отмены, overhead
                                контроллера.


 Протокол
 До запуска фиксируются workload, бюджет, минимальное качество, baseline, число
 повторений и правило статистического решения. Использовать одинаковые
 модель/ревизию, контекст, параметры sampling и сопоставимую нагрузку. Отдельно
 оценивать cold/warm, batch 1/concurrency, idle/loaded. Перемешивать порядок запусков,
 учитывать троттлинг. Публиковать raw data, environment, медианы, разброс и интервалы
 неопределённости.

 Baseline
 Default runtime; вручную настроенная конфигурация; простые эвристики; статические
 cgroups для Resource Manager; конкурирующие ядра/движки; single-GPU/single-node для
 parallel/cluster. Сравнение качества разных квантизаций отдельно от speedup той же
 модели.

 Цели, а не обещания
 AutoTune: 1.2–1.5x в сценариях с неоптимальным default. Advanced decoding: до 2x и
 выше в подходящих случаях. Ядра: 1.1–2x для отдельных операций с обязательной
 проверкой E2E. Memory: 10–40% экономии в подходящих сценариях. Не перемножать
 отдельные ускорения; отрицательные результаты допустимы и публикуются.




BASELINE PLAN | 01.12.2026                                                                                      29
ADAPTIVE / MASTER ROADMAP 2.0




 08 / Исследовательская программа
   RQ       Вопрос / результат

   1        Предсказание пикового потребления памяти.

   2        Предсказание скорости до загрузки модели.

   3        Многокритериальный AutoTune.

   4        Отзывчивость ПК под нагрузкой LLM.

   5        Предсказание memory pressure / OOM.

   6        Оптимизация неоднородных GPU.

   7        Размещение и кеширование MoE-экспертов.

   8        Динамическое speculative decoding.

   9        Адаптивное управление KV-cache.

   10       Ускорение batch size 1 собственными ядрами.

   11       Автоматический kernel dispatch.

   12       Аппаратно-зависимая квантизация.

   13       Совместная оптимизация runtime и kernels.

   14       Эффективность малых локальных агентов.

   15       Перенос профилей между устройствами.

   16       Распределённое планирование по локальной сети.

   17       Энергия на успешно выполненную задачу.

   18       Сокращение вычислений при оптимизации контекста.


 Каждое исследование: гипотеза, baseline, frozen test set, reproducible protocol, статистический анализ,
 ограничения и GO/NO-GO. Публикация научного вклада только при наличии доказательств.




BASELINE PLAN | 01.12.2026                                                                                 30
ADAPTIVE / MASTER ROADMAP 2.0




 09 / Репозиторий и документация
 Целевые модули (создавать только при реализации
 соответствующей фазы)
 src/adaptive/{core, hardware, capabilities, diagnostics, config, monitor}

 src/adaptive/runtimes/{llamacpp, exllama, mlx, vllm, sglang, native, ...}

 src/adaptive/optimization/{planner, autotune, resources, memory, parallel, ...}

 src/adaptive/models/{registry, huggingface, recommend, conversion, storage}

 src/adaptive/{benchmark, prediction, workload, context, agents, cluster, packs}

 src/adaptive/{cli, tui}; kernels/{triton, tilelang, cuda, hip, metal, cpu}

 native/; desktop/; website/; research/; benchmarks/; datasets/; tests/; docs/

 Документы и артефакты

   Документ                           Назначение

   MASTER_ROADMAP.md /                Базовый порядок фаз / текущий статус и следующий разрешённый шаг.
   PROGRESS.md

   PRODUCT_VISION.md /                Концепция, интерфейсы, границы ответственности.
   ARCHITECTURE.md

   DECISIONS.md / ADR /               История изменений, критерии переходов, выпуск.
   RELEASE_CRITERIA.md

   TECHNOLOGY_REGISTRY.md             Версии, capabilities, реальные результаты на оборудовании.
   / COMPATIBILITY_MATRIX.md

   RUNTIME_SPEC.md /                  Контракты ключевых компонентов.
   OPTIMIZER_SPEC.md / RESO
   URCE_MANAGER_SPEC.md

   BENCHMARK_PROTOCOL.md              Методология, гипотезы, наборы тестов.
   / SCIENTIFIC_ROADMAP.md

   MODEL_HUB_SPEC.md /                Модельный каталог и низкоуровневые оптимизации.
   KERNEL_DEVELOPMENT.md

   README.md /                        Установка, вклад, security policy и права распространения.
   CONTRIBUTING.md /
   SECURITY.md / LICENSE


 CI: линтеры, типы, unit/integration, пакетирование, hardware regression на доступных стендах. Не
 объявлять тесты на эмуляторе подтверждением GPU-совместимости.




BASELINE PLAN | 01.12.2026                                                                                31
ADAPTIVE / MASTER ROADMAP 2.0




 10 / Релизы, ресурсы и старт
   Горизонт (ориентир)          Результат

   1 месяц                      Рефакторинг, hardware profiler, benchmark foundation.

   2–3 месяца                   Runtime management, AutoTune, первый значимый публичный релиз 0.3.

   4–6 месяцев                  Resource Manager, Model Hub, первые дополнительные runtime.

   6–12 месяцев                 Heterogeneous/multi-GPU, advanced decoding, память.

   12–18 месяцев                Квантизация, собственные ядра, экспериментальные улучшения.

   18–24 месяца                 Native runtime / workload / context / agents.

   24–36 месяцев                Cluster, Community Bench, production 1.0.


 Горизонты предварительные, зависят от доказанного выигрыша, наличия оборудования
 и контрибьюторов. При блокере по железу фаза остаётся BLOCKED до доступа к
 подходящему стенду; не объявляется готовой на основе моков.

   ПЕРВЫЙ ШАГ: PHASE 0

   Не начинаем писать новый AutoTune, GUI, Triton или Hugging Face до аудита старого
   репозитория и выполнения Phase 0. Сначала получить baseline, сохранить legacy,
   удалить лишние зависимости и подтвердить работающий локальный inference.


 Текущая исходная точка
 По предыдущему обсуждению: экспериментальный RC 0.1.0, llama.cpp, CLI, hardware
 inspection, lifecycle, TOML/Pydantic и тестовая инфраструктура. Точный объём повторного
 использования и состояние лицензий неизвестны до аудита. Первичный стенд: Linux на
 ноутбуке с 16 ГБ RAM; CUDA, AMD, Apple и multi-GPU потребуют реального
 дополнительного оборудования.

 Внешняя проверка
 Этот документ фиксирует согласованный план, а не новый аудит конкурентных продуктов или версий
 технологий. Проверка актуальности технических кандидатов по upstream-документации входит в
 соответствующую фазу. Никакие показатели ускорения не заявлены как уже полученные.




BASELINE PLAN | 01.12.2026                                                                           32
ADAPTIVE / MASTER ROADMAP 2.0




 Приложение / Upstream references
 Начальный перечень официальных проектов для проверки возможностей, лицензий и
 версий перед интеграцией. Ссылки служат точками входа, а не подтверждением
 совместимости всех перечисленных функций.

   Проект                       Репозиторий / документация

   llama.cpp                    github.com/ggml-org/llama.cpp

   ExLlamaV3                    github.com/turboderp-org/exllamav3

   vLLM                         github.com/vllm-project/vllm

   SGLang                       github.com/sgl-project/sglang

   MLX-LM                       github.com/ml-explore/mlx-lm

   KTransformers                github.com/kvcache-ai/ktransformers

   TensorRT-LLM                 github.com/NVIDIA/TensorRT-LLM

   FlashInfer                   github.com/flashinfer-ai/flashinfer

   Triton                       github.com/triton-lang/triton

   TileLang                     github.com/tile-ai/tilelang

   Hugging Face Hub             huggingface.co/docs/huggingface_hub

   EXO                          github.com/exo-explore/exo

   Linux PSI / cgroups          docs.kernel.org/accounting/psi.html;
                                docs.kernel.org/admin-guide/cgroup-v2.html


 Конец базового плана 2.0. Все будущие решения должны быть трассируемы к фазе,
 критерию завершения и зафиксированному экспериментальному результату.




BASELINE PLAN | 01.12.2026                                                       33
