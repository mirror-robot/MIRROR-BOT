function build_signal_model()
% Builds mirror_signal.slx: angle command -> servo pulse -> PCA9685 12-bit ticks -> angle actually commanded.
% Same maths as angleToTicks() in firmware/Follower_arm/arduino/follower_arm/motion.h.
%
%   angle (deg) -> pulse = 600 + angle/180*1800 us -> ticks = floor(pulse*4096*50/1e6 + 0.5)
%   -> pulse back = ticks / (4096*50) -> angle back -> error vs the command
here = fileparts(mfilename('fullpath'));
m = 'mirror_signal';
if bdIsLoaded(m), close_system(m, 0); end
new_system(m);
set_param(m, 'Solver', 'ode1', 'FixedStep', '1e-3', 'StopTime', '2');

add_block('simulink/Sources/Ramp',            [m '/Angle command 0 to 180 deg'], 'slope', '90', 'Position', [30 50 80 80]);
add_block('simulink/Discontinuities/Saturation', [m '/Joint limit'], 'UpperLimit', '180', 'LowerLimit', '0', 'Position', [110 50 150 80]);
add_block('simulink/Math Operations/Gain',    [m '/deg to us'], 'Gain', '1800/180', 'Position', [180 50 240 80]);
add_block('simulink/Math Operations/Bias',    [m '/+600 us'], 'Bias', '600', 'Position', [270 50 330 80]);
add_block('simulink/Math Operations/Gain',    [m '/us to ticks'], 'Gain', '4096*50/1e6', 'Position', [360 50 430 80]);
add_block('simulink/Math Operations/Bias',    [m '/+0.5 round'], 'Bias', '0.5', 'Position', [460 50 520 80]);
add_block('simulink/Math Operations/Rounding Function', [m '/floor (integer ticks)'], 'Operator', 'floor', 'Position', [550 50 620 80]);
add_block('simulink/Math Operations/Gain',    [m '/ticks to us'], 'Gain', '1e6/(4096*50)', 'Position', [650 50 720 80]);
add_block('simulink/Math Operations/Bias',    [m '/-600 us'], 'Bias', '-600', 'Position', [750 50 810 80]);
add_block('simulink/Math Operations/Gain',    [m '/us to deg'], 'Gain', '180/1800', 'Position', [840 50 900 80]);
add_block('simulink/Math Operations/Sum',     [m '/error'], 'Inputs', '+-', 'Position', [930 90 950 120]);
add_block('simulink/Sinks/To Workspace',      [m '/logErr'], 'VariableName', 'logErr', 'SaveFormat', 'Timeseries', 'Position', [1000 90 1060 120]);
add_block('simulink/Sinks/Scope',             [m '/Angle error (deg)'], 'Position', [1000 140 1040 170]);

chain = {'Angle command 0 to 180 deg', 'Joint limit', 'deg to us', '+600 us', 'us to ticks', '+0.5 round', ...
         'floor (integer ticks)', 'ticks to us', '-600 us', 'us to deg'};
for i = 1:numel(chain) - 1
    add_line(m, [chain{i} '/1'], [chain{i + 1} '/1']);
end
add_line(m, 'us to deg/1', 'error/1');
add_line(m, 'Joint limit/1', 'error/2', 'autorouting', 'on');
add_line(m, 'error/1', 'logErr/1');
add_line(m, 'error/1', 'Angle error (deg)/1');

a = Simulink.Annotation([m '/note']);
a.Text = 'PCA9685 resolution check: how far can the 12-bit tick rounding move a servo from the commanded angle?';
a.Position = [30 10]; a.FontSize = 12;
save_system(m, fullfile(here, [m '.slx']));
fprintf('saved %s\n', fullfile(here, [m '.slx']));
end
