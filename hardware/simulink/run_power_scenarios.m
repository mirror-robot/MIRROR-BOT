function run_power_scenarios()
% Builds both models, runs the power scenarios and the signal check, and writes
% results/power_circuit.png, results/signal_model.png and results/results.json (used by the presentation).
%
% ASSUMPTIONS (datasheet-typical, NOT measured on our arm; replace with bench data):
%   MG996R at 6 V: ~2.5 A stall/start-up spike (40 ms), ~0.9 A moving (0.6 s), ~0.15 A holding.
%   MG996R minimum operating voltage 4.8 V.
%   Supply+cable 30 mOhm, fuse 10 mOhm, E-stop 5 mOhm, wire to PCA9685 30 mOhm, capacitor ESR 20 mOhm, 100 uF decoupling on the PCA9685 board (assumed).
here = fileparts(mfilename('fullpath'));
out = fullfile(here, 'results');
if ~exist(out, 'dir'), mkdir(out); end
addpath(here);
m = 'mirror_power';
VMIN_SERVO = 4.8;

% ---- Build, and check the polarity of the source and loads by simulation ----
ok = false;
for flipSource = [false true]
    for flipLoad = [false true]
        build_power_model(flipSource, flipLoad);
        load_system(m);
        r = sim(m, 'StopTime', '1.5');
        v = r.logV.Data;
        if all(isfinite(v)) && min(v) > 0 && max(v) < 6.05 && min(v) < 5.99
            ok = true; break
        end
        close_system(m, 0);
    end
    if ok, break, end
end
assert(ok, 'Could not find a consistent wiring polarity');
fprintf('polarity ok (flipSource=%d flipLoad=%d)\n', flipSource, flipLoad);

% ---- Scenarios ----
stagger = 0.5 + 0.4 * (0:5);        % what gentleStartup() does: one servo every 400 ms
together = 0.5 * ones(1, 6);
S = struct('name', {}, 'label', {}, 'starts', {}, 'C', {}, 'Rwire', {});
S(1) = struct('name', 'A', 'label', 'All 6 servos at once, no capacitor', 'starts', together, 'C', 1e-9, 'Rwire', 0.03);
S(2) = struct('name', 'B', 'label', 'All 6 at once, 2200 uF', 'starts', together, 'C', 2200e-6, 'Rwire', 0.03);
S(3) = struct('name', 'C', 'label', 'Staggered 400 ms, no capacitor', 'starts', stagger, 'C', 1e-9, 'Rwire', 0.03);
S(4) = struct('name', 'D', 'label', 'Staggered 400 ms, 2200 uF (our design)', 'starts', stagger, 'C', 2200e-6, 'Rwire', 0.03);
S(5) = struct('name', 'E', 'label', 'All 6 at once, 2200 uF, thin wire (150 mOhm)', 'starts', together, 'C', 2200e-6, 'Rwire', 0.15);
stopT = 4;

for k = 1:numel(S)
    in = Simulink.SimulationInput(m);
    in = in.setModelParameter('StopTime', num2str(stopT));
    in = in.setVariable('Cbulk', S(k).C, 'Workspace', m);
    in = in.setVariable('Rwire', S(k).Rwire, 'Workspace', m);
    for j = 1:6
        in = in.setVariable(sprintf('I%d', j), local_current(S(k).starts(j), stopT), 'Workspace', m);
    end
    r = sim(in);
    t = r.logV.Time; v = r.logV.Data;
    ti = r.logI.Time; i = abs(r.logI.Data);
    S(k).Vmin = min(v);
    S(k).Ipeak = max(i);
    below = v < VMIN_SERVO;
    S(k).msBelow = 1000 * sum(diff(t) .* below(1:end-1));
    S(k).t = t; S(k).v = v; S(k).ti = ti; S(k).i = i;
    fprintf('%s  %-48s Vmin=%.2f V  Ipeak=%.1f A  below %.1f V for %.0f ms\n', S(k).name, S(k).label, S(k).Vmin, S(k).Ipeak, VMIN_SERVO, S(k).msBelow);
end

disp('stage: diagram picture'); drawnow;
% ---- Diagram picture ----
print(['-s' m], '-dpng', '-r170', fullfile(out, 'power_circuit.png'));
close_system(m, 0);

% (No MATLAB plots: figures do not work in batch mode here. The deck draws the charts from results.json.)

% ---- Signal path model ----
disp('stage: signal model'); drawnow;
build_signal_model();
load_system('mirror_signal');
r = sim('mirror_signal');
e = r.logErr.Data;
sig.maxErrDeg = max(abs(e));
sig.tickDeg = 180 / 1800 * (1e6 / (4096 * 50));
sig.tickUs = 1e6 / (4096 * 50);
fprintf('signal path: tick = %.3f us = %.3f deg, max rounding error %.3f deg\n', sig.tickUs, sig.tickDeg, sig.maxErrDeg);
print('-smirror_signal', '-dpng', '-r170', fullfile(out, 'signal_model.png'));
close_system('mirror_signal', 0);

disp('stage: results file'); drawnow;
% ---- Results file for the presentation (series thinned to 25 ms) ----
gridT = (0:0.025:stopT)';
res.assumptions = struct('Ipeak', 2.5, 'IpeakMs', 40, 'Irun', 0.9, 'Ihold', 0.15, 'Vservo_min', VMIN_SERVO, 'Vsupply', 6);
res.time = gridT';
for k = 1:numel(S)
    res.scenarios(k) = struct('name', S(k).name, 'label', S(k).label, 'Vmin', S(k).Vmin, 'Ipeak', S(k).Ipeak, ...
        'msBelow', S(k).msBelow, 'rail', min_in_window(S(k).t, S(k).v, gridT)');
end
res.signal = sig;
fid = fopen(fullfile(out, 'results.json'), 'w'); fwrite(fid, jsonencode(res, 'PrettyPrint', true)); fclose(fid);
disp('done');
end

function ts = local_current(t0, tEnd)
Iidle = 0.01; Ipeak = 2.5; Irun = 0.9; Ihold = 0.15;
t = [0, t0, t0 + 0.001, t0 + 0.040, t0 + 0.041, t0 + 0.60, t0 + 0.601, tEnd];
i = [Iidle, Iidle, Ipeak, Ipeak, Irun, Irun, Ihold, Ihold];
[t, keep] = unique(t);
ts = timeseries(i(keep)', t');
end

function y = min_in_window(t, v, gridT)
% Lowest rail voltage in each 25 ms window, so thin dips are not lost when thinning.
y = zeros(size(gridT));
for n = 1:numel(gridT)
    sel = t >= gridT(n) & t < gridT(n) + 0.025;
    if any(sel), y(n) = min(v(sel)); elseif n > 1, y(n) = y(n - 1); else, y(n) = v(1); end
end
end
