// copy_beh: stand-in for the copy engines (chan_dma) of a stack: takes a command per channel, answers after a while; pages with a number that ends in 7 are lost (er_* before the answer), a count of 0 is refused.
`default_nettype none
module copy_beh #(
    parameter int NCH = 2
) (
    input  wire                  clk,
    input  wire                  rst_n,
    input  wire  [NCH-1:0]       cp_valid,
    output logic [NCH-1:0]       cp_ready,
    input  wire  [75:0]          cp_d,          // {tag 8, win, list, write, page 22, lane 2, word 25, count 16}
    output logic [NCH-1:0]       dn_valid,
    output logic [NCH-1:0][7:0]  dn_tag,
    output logic [NCH-1:0][3:0]  dn_err,
    output logic [NCH-1:0]       er_valid,
    output logic [NCH-1:0][21:0] er_page,
    output logic [NCH-1:0][1:0]  er_lane,
    output logic [NCH-1:0][3:0]  er_code
);
    for (genvar i = 0; i < NCH; i++) begin : ch
        typedef struct {logic [75:0] c; int left;} job_t;
        job_t q [$];
        always @(posedge clk) begin
            cp_ready[i] <= rst_n && q.size() < 4 && $urandom_range(3) != 0;
            {dn_valid[i], er_valid[i]} <= '0;
            if (rst_n) begin
                if (cp_valid[i] && cp_ready[i]) q.push_back('{cp_d, $urandom_range(600) + 50});
                for (int k = 0; k < q.size(); k++) q[k].left--;
                for (int k = 0; k < q.size(); k++) if (q[k].left <= 0) begin
                    automatic logic bad = q[k].c[45:43] == 3'd7;        // the page
                    if (bad && q[k].left == 0) begin er_valid[i] <= 1'b1; er_page[i] <= q[k].c[64:43]; er_lane[i] <= q[k].c[42:41]; er_code[i] <= 4'd1; end
                    if (!bad || q[k].left < -3) begin
                        dn_valid[i] <= 1'b1; dn_tag[i] <= q[k].c[75:68]; dn_err[i] <= q[k].c[15:0] == '0 ? 4'd2 : 4'(bad);
                        q.delete(k);
                        break;
                    end
                end
            end
        end
    end
endmodule
`default_nettype wire
