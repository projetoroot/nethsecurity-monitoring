# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply small, exact-anchor changes to the user-supplied ns-ui build."""
from pathlib import Path
BASE = Path(__file__).parent

def once(s, anchor, replacement):
    if s.count(anchor) != 1:
        raise ValueError("Âncora incompatível: " + anchor[:120])
    return s.replace(anchor, replacement, 1)

def patch(path, data):
    s = data.decode("utf-8")
    if path.endswith("/ns.telegraf"):
        s = once(s, "def metrics_history(args):", (BASE/"metrics.py.txt").read_text()+(BASE/"energy_bridge.py.txt").read_text()+"def metrics_history(args):")
        s = once(s, "    latency_quality = latency_and_quality_report(start, end, step)\n", "    latency_quality = latency_and_quality_report(start, end, step)\n    temperature, temperature_summary = _pr_temperature_history(start, end, step)\n")
        s = once(s, '        "latency_quality": latency_quality,', '        "latency_quality": latency_quality,\n        "temperature": temperature,\n        "temperature_summary": temperature_summary,\n        "energy": _pr_energy_call("history", start, end, step),')
        s = once(s, "cmd = sys.argv[1]", (BASE/"thermal_rpc.py.txt").read_text()+"cmd = sys.argv[1]")
        s = once(s, '                "list-alerts": {},', '                "list-alerts": {},\n                "pr-temperature-get": {},\n                "pr-temperature-set": {"warning": 0, "critical": 0, "emergency": 0, "previous": []},')
        s = once(s, '    elif action == "list-alerts":', '    elif action in ("pr-temperature-get", "pr-temperature-set"):\n        try:\n            args = json.loads(sys.stdin.read(8192)) if action == "pr-temperature-set" else {}\n        except (ValueError, TypeError):\n            args = None\n        print(json.dumps(_pr_limits_rpc(action, args)))\n    elif action == "list-alerts":')
    elif path.endswith("/ns.dashboard"):
        s = once(s, "def system_info():", (BASE/"dashboard.py.txt").read_text()+(BASE/"energy_bridge.py.txt").read_text()+"def system_info():")
        s = once(s, "    ret['storage'] = get_storage()\n", "    ret['storage'] = get_storage()\n    ret['temperature'] = _pr_temperature_current()\n    ret['energy'] = _pr_energy_call('current')\n")
    elif "MetricsView-" in path:
        # Existing chart component handles unit suffix and time range automatically.
        anchor = "let ee=h("
        s = once(s, anchor, "let prIndividual=h(()=>prChart(E.value?.temperature)),prSummary=h(()=>prChart(E.value?.temperature_summary)),prPower=h(()=>prChart(E.value?.energy?.power)),prEnergy=h(()=>prChart(E.value?.energy?.energy));function prChart(data){return data?.labels?.length?{labels:Q(data.labels),datasets:$(data,se,ce,u.isLight)}:null}let ee=h(")
        anchor = 'y(P(F),{tag:`h5`,class:`col-span-full uppercase`},{default:l(()=>[_(O(P(c)(`standalone.metrics.network_section`))'
        extra = 'y(P(F),{tag:`h5`,class:`col-span-full uppercase`},{default:l(()=>[_(`Temperaturas do hardware`)]),_:1}),y(Z,{title:`Temperatura média e máxima`,chart:prSummary.value,"dataset-suffix":`°C`,"show-legend":!1,loading:P(k)},null,8,[`chart`,`loading`]),y(Z,{title:`Temperatura por sensor`,chart:prIndividual.value,"dataset-suffix":`°C`,"show-legend":!1,loading:P(k)},null,8,[`chart`,`loading`]),'
        energy = 'E.value?.energy?(I(),S(M,null,[y(P(F),{tag:`h5`,class:`col-span-full uppercase`},{default:l(()=>[_("Energia do processador (RAPL)")]),_:1}),y(Z,{title:`Potência média por intervalo`,chart:prPower.value,"dataset-suffix":` W`,"show-legend":!1,loading:P(k)},null,8,[`chart`,`loading`]),y(Z,{title:`Energia do pacote por intervalo`,chart:prEnergy.value,"dataset-suffix":` Wh`,"show-legend":!1,loading:P(k)},null,8,[`chart`,`loading`])],64)):g(``,!0),'
        s = once(s, anchor, extra+energy+anchor)
        s = once(s, 'import{$ as e,', 'import{An as prButton,vn as prInput,$ as e,')
        s = once(s, 'var Z=A(', (BASE/"thermal_ui.js.txt").read_text()+'var Z=A(')
        s = once(s, '{name:`alerts`,label:n(`standalone.metrics.tabs.alerts`)}]', '{name:`alerts`,label:n(`standalone.metrics.tabs.alerts`)},{name:`thermal`,label:`Configuração térmica`}]')
        s = once(s, 'i.value===`alerts`?n(`standalone.metrics.alerts_description`):n(`standalone.metrics_monitor.description`)', 'i.value===`thermal`?`Configure os limites preventivos de temperatura do hardware.`:i.value===`alerts`?n(`standalone.metrics.alerts_description`):n(`standalone.metrics_monitor.description`)')
        s = once(s, ':(I(),N(ze,{key:1}))]))}});', ':P(i)===`thermal`?(I(),N(PRThermalSettings,{key:2})):(I(),N(ze,{key:1}))]))}});')
    elif "StandaloneDashboardView-" in path:
        # Additional read-only section in the existing system card; no auth or routing change.
        anchor = 'B(`div`,De,['
        # Use explicit null checks so 0 degrees is never rendered as missing.
        extra = '''const PRTemperatureCard=H({__name:`PRTemperatureCard`,props:{temperature:{}},setup(props){const fmt=new Intl.NumberFormat(`pt-BR`,{maximumFractionDigits:1});return ()=>B(`section`,{class:`py-3 space-y-2`},[
            B(`div`,{class:`font-semibold`},`Monitoramento térmico`),
            props.temperature?.sensors?.length ? B(`div`,{class:`grid grid-cols-2 gap-x-4 gap-y-2`},[
                ...[[`CPU média`,props.temperature.cpu_avg],[`CPU máxima`,props.temperature.cpu_max],[`SoC média`,props.temperature.soc_avg],[`Limite crítico da CPU`,props.temperature.cpu_crit]].map(([label,value])=>B(`div`,{key:label},[
                    B(`div`,{class:`text-xs text-tertiary-neutral`},label),
                    B(`div`,{class:`text-base font-semibold`},value==null?`–`:`${fmt.format(Number(value))} °C`)
                ]))
            ]) : B(`div`,{class:`text-sm text-gray-500 dark:text-gray-400`},`Sem dados recentes de temperatura`)
        ])}});'''
        energy = """const PREnergyCard=H({__name:"PREnergyCard",props:{energy:{}},setup(props){const fmt=new Intl.NumberFormat("pt-BR",{maximumFractionDigits:2});return ()=>props.energy?B("section",{class:"py-3 space-y-2"},[
            B("div",{class:"font-semibold"},"Energia do processador"),
            B("div",{class:"grid grid-cols-2 gap-x-4 gap-y-2"},[
                ...[["Pacote (CPU/SoC)",props.energy.package_w],["Núcleos (incluídos)",props.energy.core_w]].map(([label,value])=>B("div",{key:label},[
                    B("div",{class:"text-xs text-tertiary-neutral"},label),
                    B("div",{class:"text-base font-semibold"},value==null?"–":fmt.format(value)+" W")
                ]))
            ]),
            B("div",{class:"text-xs text-tertiary-neutral"},"RAPL · não mede o consumo na tomada")
        ]):null}});"""
        s = once(s, 'var me={class:', extra+energy+'var me={class:')
        s = once(s, anchor, 'j(PRTemperatureCard,{temperature:d.value?.temperature},null,8,[`temperature`]),j(PREnergyCard,{energy:d.value?.energy},null,8,[`energy`]),'+anchor)
    else:
        raise ValueError("Arquivo não suportado: "+path)
    return s.encode("utf-8")
