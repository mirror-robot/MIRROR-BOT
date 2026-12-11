function build_power_model(flipSource, flipLoad)  % flipLoad kept for compatibility, see below
% Builds mirror_power.slx: the servo power circuit of the follower arm.
%
%   PSU 6 V --[Isense]--[fuse]--[E-stop]--+--[ESR]--||-- GND     (bulk capacitor)
%                                         |
%                                      [wire R+L]
%                                         |
%                              PCA9685 V+ rail --+-- servo 1..6 (current loads)
%
% Needs only Simulink + Simscape (Foundation library). No Simscape Electrical.
% Servo currents are datasheet-typical estimates, not measurements (see run_power_scenarios.m).
if nargin < 1, flipSource = false; end
if nargin < 2, flipLoad = false; end   % servo loads: rail on RConn2, ground on LConn1; positive control current = current drawn from the rail

here = fileparts(mfilename('fullpath'));
m = 'mirror_power';
if bdIsLoaded(m), close_system(m, 0); end
load_system('fl_lib'); load_system('nesl_utility'); load_system('simulink');
new_system(m);

% ---- Parameters live inside the model, so the .slx opens and runs by itself ----
hws = get_param(m, 'ModelWorkspace');
p = default_params();
for f = fieldnames(p)'
    hws.assignin(f{1}, p.(f{1}));
end
for k = 1:6
    hws.assignin(sprintf('I%d', k), servo_current(0.5, 3.5));
end

set_param(m, 'Solver', 'ode23t', 'StopTime', '4', 'MaxStep', '5e-4', 'RelTol', '1e-4');

% ---- Blocks ----
E = 'fl_lib/Electrical/';
refN = 0;
    function r = addref(x, y)       % one ground symbol per part keeps the drawing readable
        refN = refN + 1;
        r = sprintf('GND%d', refN);
        blk = put(find_blk(E, 'Electrical Elements', 'Electrical Reference'), m, r, [x y x + 30 y + 25], 'up');
        set_param(blk, 'ShowName', 'off');
    end
n = @(name, port) [name '/' port];

psu   = put(find_blk(E, 'Electrical Sources', 'DC Voltage Source'), m, 'PSU 6V', [40 120 80 160], 'down');
set_param(psu, 'v0', 'Vsup', 'v0_unit', 'V');
rsup  = res(m, 'PSU output + cable', 'Rsup',  [130 100 190 130]);
isens = put(find_blk(E, 'Electrical Sensors', 'Current Sensor'), m, 'Current into arm', [220 95 280 135], 'right');
rfuse = res(m, 'Fuse', 'Rfuse', [310 100 370 130]);
sw    = put(find_blk(E, 'Electrical Elements', 'Switch'), m, 'E-stop switch', [400 95 460 135], 'right');
set_param(sw, 'R_closed', 'Rsw', 'R_closed_unit', 'Ohm', 'Threshold', '0.5', 'Threshold_unit', '1');
add_block('simulink/Sources/Constant', [m '/E-stop cmd'], 'Value', 'estop', 'Position', [400 20 440 40], 'ShowName', 'off');
swps  = put(find_blk('nesl_utility/', '', 'Simulink-PS Converter'), m, 'to PS', [450 20 480 40], 'right');
set_param(swps, 'Unit', '1', 'ShowName', 'off');
resr  = put(find_blk(E, 'Electrical Elements', 'Resistor'), m, 'Bulk cap ESR', [510 190 550 230], 'down');
set_param(resr, 'R', 'ESR', 'R_unit', 'Ohm');
cap   = put(find_blk(E, 'Electrical Elements', 'Capacitor'), m, 'Bulk capacitor', [510 270 550 310], 'down');
set_param(cap, 'c', 'Cbulk', 'c_unit', 'F', 'vc_specify', 'on', 'vc_priority', 'high', 'vc', 'Vsup', 'vc_unit', 'V');
rwire = res(m, 'Wire R', 'Rwire', [580 100 640 130]);
lwire = put(find_blk(E, 'Electrical Elements', 'Inductor'), m, 'Wire L', [670 100 730 130], 'right');
set_param(lwire, 'l', 'Lwire', 'l_unit', 'H', 'i_L_specify', 'on', 'i_L_priority', 'high', 'i_L', '0.06', 'i_L_unit', 'A');
vsens = put(find_blk(E, 'Electrical Sensors', 'Voltage Sensor'), m, 'PCA9685 V+ rail', [780 170 820 210], 'down');
set_param(vsens, 'ShowName', 'off');
capr  = put(find_blk(E, 'Electrical Elements', 'Capacitor'), m, 'PCA9685 board capacitor', [860 170 900 210], 'down');
set_param(capr, 'ShowName', 'off');
set_param(capr, 'c', 'Crail', 'c_unit', 'F', 'vc_specify', 'on', 'vc_priority', 'high', 'vc', 'Vsup', 'vc_unit', 'V');
solv  = put(find_blk('nesl_utility/', '', 'Solver Configuration'), m, 'Solver', [150 230 200 260], 'right');

% ---- Six servo loads in a row ----
s = cell(1, 6);
for k = 1:6
    x = 1000 + 210 * (k - 1);
    s{k} = sprintf('Servo %d', k);
    src = put(find_blk(E, 'Electrical Sources', 'Controlled Current Source'), m, s{k}, [x 170 x + 40 210], 'up');
    set_param(src, 'ShowName', 'off');
    fw  = add_block('simulink/Sources/From Workspace', [m sprintf('/I%d', k)], 'VariableName', sprintf('I%d', k), ...
        'SampleTime', '0', 'Interpolate', 'on', 'OutputAfterFinalValue', 'Holding final value', ...
        'Position', [x - 130 100 x - 85 120], 'ShowName', 'off');
    cv = put(find_blk('nesl_utility/', '', 'Simulink-PS Converter'), m, sprintf('PS%d', k), [x - 65 100 x - 25 120], 'right');
    set_param(cv, 'Unit', 'A', 'ShowName', 'off');
    add_line(m, sprintf('I%d/1', k), sprintf('PS%d/1', k));
    add_line(m, sprintf('PS%d/RConn1', k), n(s{k}, 'RConn1'));              % RConn1 = control signal
    a = Simulink.Annotation([m sprintf('/lbl%d', k)]);
    a.Text = sprintf('Servo %d (joint %d)', k, k - 1); a.Position = [x - 20 285]; a.FontSize = 12;
end

% ---- Measurements out ----
vconv = put(find_blk('nesl_utility/', '', 'PS-Simulink Converter'), m, 'V conv', [790 330 830 350], 'right');
set_param(vconv, 'Unit', 'V', 'ShowName', 'off');
iconv = put(find_blk('nesl_utility/', '', 'PS-Simulink Converter'), m, 'I conv', [300 20 340 40], 'right');
set_param(iconv, 'Unit', 'A', 'ShowName', 'off');
add_block('simulink/Sinks/To Workspace', [m '/logV'], 'VariableName', 'logV', 'SaveFormat', 'Timeseries', 'Position', [860 325 920 355], 'ShowName', 'off');
add_block('simulink/Sinks/To Workspace', [m '/logI'], 'VariableName', 'logI', 'SaveFormat', 'Timeseries', 'Position', [370 15 430 45], 'ShowName', 'off');
add_block('simulink/Sinks/Scope', [m '/Rail voltage'], 'Position', [860 370 900 400]);
add_block('simulink/Sinks/Scope', [m '/PSU current'], 'Position', [370 60 410 90]);
add_line(m, 'V conv/1', 'logV/1');   add_line(m, 'V conv/1', 'Rail voltage/1');
add_line(m, 'I conv/1', 'logI/1');   add_line(m, 'I conv/1', 'PSU current/1');
add_line(m, 'E-stop cmd/1', 'to PS/1');

% ---- Wiring (names only; Simscape lets many ports share one node) ----
if flipSource, pPlus = 'RConn1'; pMinus = 'LConn1'; else, pPlus = 'LConn1'; pMinus = 'RConn1'; end
add_line(m, n('PSU 6V', pPlus), n('PSU output + cable', 'LConn1'));
add_line(m, n('PSU output + cable', 'RConn1'), n('Current into arm', 'LConn1'));
add_line(m, n('Current into arm', 'RConn2'), n('Fuse', 'LConn1'));
add_line(m, n('Fuse', 'RConn1'), n('E-stop switch', 'LConn1'));
add_line(m, n('to PS', 'RConn1'), n('E-stop switch', 'RConn1'));                      % RConn1 = control signal
add_line(m, n('E-stop switch', 'RConn2'), n('Wire R', 'LConn1'));        % the arm bus
add_line(m, n('E-stop switch', 'RConn2'), n('Bulk cap ESR', 'LConn1'));
add_line(m, n('Bulk cap ESR', 'RConn1'), n('Bulk capacitor', 'LConn1'));
add_line(m, n('Wire R', 'RConn1'), n('Wire L', 'LConn1'));
% the PCA9685 V+ rail: sensor, board capacitor and the six servos share this node
add_line(m, n('Wire L', 'RConn1'), n('PCA9685 V+ rail', 'LConn1'));
add_line(m, n('PCA9685 V+ rail', 'LConn1'), n('PCA9685 board capacitor', 'LConn1'));
add_line(m, n('PCA9685 board capacitor', 'LConn1'), n(s{1}, 'RConn2'));
for k = 2:6
    add_line(m, n(s{k - 1}, 'RConn2'), n(s{k}, 'RConn2'));
end
add_line(m, n('Current into arm', 'RConn1'), 'I conv/LConn1');
add_line(m, n('PCA9685 V+ rail', 'RConn1'), 'V conv/LConn1');
% ground: one symbol under each part
g = addref(45, 190);  add_line(m, n('PSU 6V', pMinus), n(g, 'LConn1'));  add_line(m, 'Solver/RConn1', n(g, 'LConn1'));
g = addref(520, 335); add_line(m, n('Bulk capacitor', 'RConn1'), n(g, 'LConn1'));
g = addref(790, 245); add_line(m, n('PCA9685 V+ rail', 'RConn2'), n(g, 'LConn1'));
g = addref(870, 245); add_line(m, n('PCA9685 board capacitor', 'RConn1'), n(g, 'LConn1'));
for k = 1:6
    x = 1000 + 210 * (k - 1);
    g = addref(x + 25, 245);
    % rail side = RConn2 (top), ground side = LConn1 (bottom)
    add_line(m, n(s{k}, 'LConn1'), n(g, 'LConn1'));
end

% ---- Notes on the diagram ----
lab = Simulink.Annotation([m '/lblV']); lab.Text = 'V+ rail sensor'; lab.Position = [745 265]; lab.FontSize = 11;
lab = Simulink.Annotation([m '/lblC']); lab.Text = 'PCA9685 board cap'; lab.Position = [835 265]; lab.FontSize = 11;
note(m, 'MIRROR follower arm: servo power circuit (6 x MG996R on a PCA9685)', [40 -20 700 0]);
note(m, 'Servo loads are datasheet-typical estimates: 2.5 A start-up spike, 0.9 A moving, 0.15 A holding', [40 420 800 440]);
set_param(m, 'ZoomFactor', 'fit to view');
save_system(m, fullfile(here, [m '.slx']));
fprintf('saved %s\n', fullfile(here, [m '.slx']));
end

% ================= helpers =================

function p = default_params()
p.Vsup  = 6;          % V   regulated supply for MG996R (spec 4.8 to 7.2 V)
p.Rsup  = 0.030;      % Ohm supply output impedance + its cable
p.Rfuse = 0.010;      % Ohm fuse and holder
p.Rsw   = 0.005;      % Ohm E-stop switch, closed
p.Cbulk = 2200e-6;    % F   bulk capacitor on the arm bus
p.ESR   = 0.020;      % Ohm capacitor ESR
p.Rwire = 0.030;      % Ohm wire to the PCA9685 (out and back)
p.Lwire = 0.5e-6;     % H
p.Crail = 100e-6;     % F   decoupling on the PCA9685 board (assumed)
p.estop = 1;          % 1 = closed, 0 = pressed
end

function ts = servo_current(t0, tEnd)
% Current one servo draws when it starts moving at t0. Estimates, see run_power_scenarios.m.
Iidle = 0.01; Ipeak = 2.5; Irun = 0.9; Ihold = 0.15;
t = [0, t0, t0 + 0.001, t0 + 0.040, t0 + 0.041, t0 + 0.60, t0 + 0.601, tEnd];
i = [Iidle, Iidle, Ipeak, Ipeak, Irun, Irun, Ihold, Ihold];
[t, keep] = unique(t);
ts = timeseries(i(keep)', t');
end

function blk = find_blk(root, group, leaf)
if isempty(group), search = root; else, search = [root group]; end
all = find_system(search, 'SearchDepth', 3, 'Type', 'Block');
for i = 1:numel(all)
    flat = strrep(all{i}, newline, ' ');
    if endsWith(flat, ['/' leaf]), blk = all{i}; return; end
end
error('Block not found: %s', leaf);
end

function b = put(src, model, name, pos, orient)
b = add_block(src, [model '/' name], 'MakeNameUnique', 'off');
set_param(b, 'Position', pos, 'Orientation', orient);
end

function b = res(model, name, var, pos)
b = put(find_blk('fl_lib/Electrical/', 'Electrical Elements', 'Resistor'), model, name, pos, 'right');
set_param(b, 'R', var, 'R_unit', 'Ohm');
end

function note(model, text, pos)
a = Simulink.Annotation([model '/' strrep(text(1:min(20, end)), '/', '-')]);
a.Text = text; a.Position = pos(1:2); a.FontSize = 12;
end
